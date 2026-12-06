"""
check_store and sync_store of Copernicus Marine's files (provider ``CMEMS``, ADR-047).

The platform list ``xx.cmems.platforms`` is a station source checked by HEAD. The three
collections ``xx.cmems.monthly``, ``xx.cmems.latest`` and ``xx.cmems.history`` take the
check scope ``folders`` (D3): S3's ``ListObjectsV2`` pages of each directory of the
selection name the files, each listed file is checked by HEAD and downloaded by GET,
and only a NetCDF file of the form is written. A record of ``history/`` is kept once
(D4): a stored version stays ``current`` whatever the server's signal, ``force`` asks
again, and its sidecar keeps the record's first and last day.

S3 is served by respx: the listings by `serve_listings` (pages written by
`tests.unit.test_parsing_cmems.listing`, or the recorded pages of
``tests/fixtures/cmems``), the files by `serve_file`; any other request fails the test.
The clock of the run (`obserwator.fetch._clock`) and the writer's ``downloaded_at``
follow a fake clock on 2026-12-06 10:00 UTC.
"""

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator.datasets import CMEMS_BUCKET
from obserwator.exceptions import ObserwatorValidationError
from obserwator.store import init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_cmems import (
    ADCP,
    BUOY,
    DROGDEN,
    DROGDEN_CU,
    HEILIGENHAFEN,
    PLATFORMS,
    fixture,
    listing,
    record_file,
)

NOW = datetime(2026, 12, 6, 10, tzinfo=UTC)
PRODUCT = (
    "INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032/"
    "cmems_obs-ins_bal_phybgcwav_mynrt_na_irr_202311"
)
BASE = f"{CMEMS_BUCKET}/native/{PRODUCT}/"
VERSIONS = Path("archives", "versions", PRODUCT)
LIST = "xx.cmems.platforms"
MONTHLY = "xx.cmems.monthly"
LATEST = "xx.cmems.latest"
HISTORY = "xx.cmems.history"
TYPES = ("TG", "MO", "AD", "RF")
SIGNAL = {"ETag": '"first"', "Last-Modified": "Sun, 06 Dec 2026 05:42:00 GMT"}
REWRITTEN = {"ETag": '"second"', "Last-Modified": "Sun, 03 Jan 2027 05:42:00 GMT"}
NOVEMBER = (DROGDEN, DROGDEN_CU, BUOY, ADCP)
"""The files the listing of November 2026 names (``RF/202611/`` is empty)."""
RECORD = "history/TG/BO_TS_TG_Drogden.nc"


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, and the clock on 2026-12-06 10:00 UTC."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)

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
def server():
    """Only the routes a test gives answer; any other request fails the test."""
    with respx.mock(assert_all_called=False) as mock:
        yield mock


def serve_listings(router, held):
    """
    Answer S3's listing of the bucket; each listing asked, ``(directory, token)``.

    ``held`` maps a directory below the dataset (``monthly/TG/202611``) to the names
    it holds, or to recorded pages, the first asked without a continuation token and
    each next one with the token of the page before. Any other directory holds no
    file: S3 lists no key for it.
    """
    asked = []

    def answer(request):
        query = parse_qs(urlsplit(str(request.url)).query)
        assert (query["list-type"], query["max-keys"]) == (["2"], ["1000"])
        (prefix,) = query["prefix"]
        directory = prefix.removeprefix(f"native/{PRODUCT}/").removesuffix("/")
        asked.append((directory, query.get("continuation-token", [None])[0]))
        content = held.get(directory, [])
        if content and isinstance(content[0], bytes):
            return httpx.Response(
                200, content=content[len(tokens(asked, directory)) - 1]
            )
        files = [
            (name, 1000, SIGNAL["ETag"], "2026-12-06T05:42:00.000Z") for name in content
        ]
        return httpx.Response(200, content=listing(f"{PRODUCT}/{directory}", files))

    router.get(url__startswith=f"{CMEMS_BUCKET}?").mock(side_effect=answer)
    return asked


def tokens(asked, directory):
    """The continuation tokens of a directory's listings, in order (None: the first)."""
    return [token for name, token in asked if name == directory]


def serve_file(router, path, content, headers=SIGNAL):
    """Answer the HEAD and the GET of a file below the dataset."""
    url = f"{BASE}{path}"
    router.head(url).mock(return_value=httpx.Response(200, headers=headers))
    router.get(url).mock(
        return_value=httpx.Response(200, content=content, headers=headers)
    )


def requests_of(router, path, start=0):
    """The methods of the requests of a file below the dataset, in order."""
    url = f"{BASE}{path}"
    return [
        call.request.method
        for call in router.calls[start:]
        if str(call.request.url) == url
    ]


def headed_then_got(methods):
    """Whether a file was asked by HEAD first, and downloaded by one GET at the end."""
    return methods[0] == "HEAD" and methods.index("GET") == len(methods) - 1


def month_path(name):
    """A file's path below the dataset: ``monthly/<type>/202611/<name>``."""
    return f"monthly/{name.split('_')[2]}/202611/{name}"


def serve_november(router):
    """The listing of November 2026 and each listed file's HEAD and GET."""
    by_type = {}
    for name in NOVEMBER:
        by_type.setdefault(month_path(name).rpartition("/")[0], []).append(name)
    asked = serve_listings(router, by_type)
    for name in NOVEMBER:
        serve_file(router, month_path(name), fixture(name))
    return asked


def sync_month(raw, **options):
    return sync_store(raw, datasets=[MONTHLY], years=[2026], months=[11], **options)


def check_month(raw, **options):
    return check_store(raw, datasets=[MONTHLY], years=[2026], months=[11], **options)


def name_of(item):
    return item.archive.server_path.rpartition("/")[2]


def stored(raw):
    """Every stored file of the dataset's versions (no sidecar), relative to them."""
    top = raw / VERSIONS
    return sorted(
        path.relative_to(top).as_posix()
        for path in top.rglob("*")
        if path.is_file() and not path.name.endswith(".meta.json")
    )


def sidecar(version):
    return json.loads(Path(f"{version}.meta.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# The platform list
# --------------------------------------------------------------------------


def test_the_platform_list_is_stored_once_while_its_signal_stays(raw, server):
    serve_file(server, "index_platform.txt", fixture(PLATFORMS))

    (first,) = sync_store(raw, datasets=[LIST]).items
    (second,) = sync_store(raw, datasets=[LIST]).items

    assert (first.slot, first.status) == (f"archive:{LIST}:index_platform.txt", "new")
    assert first.version.read_bytes() == fixture(PLATFORMS)
    assert stored(raw) == [
        f"index_platform/{first.version.parent.name}/index_platform.txt"
    ]
    assert (second.status, second.version) == ("unchanged", first.version)
    assert requests_of(server, "index_platform.txt").count("GET") == 1
    (item,) = check_store(raw, datasets=[LIST]).items
    assert item.status == "current"


def test_a_platform_list_with_a_new_signal_is_a_new_version(raw, server):
    serve_file(server, "index_platform.txt", fixture(PLATFORMS))
    (first,) = sync_store(raw, datasets=[LIST]).items
    rewritten = fixture(PLATFORMS).replace(
        b"2026-12-06T11:05:11Z", b"2026-12-07T11:05:11Z"
    )
    serve_file(server, "index_platform.txt", rewritten, REWRITTEN)

    (item,) = check_store(raw, datasets=[LIST]).items
    (second,) = sync_store(raw, datasets=[LIST]).items

    assert item.status == "newer"
    assert second.status == "new"
    assert second.version != first.version
    assert second.version.read_bytes() == rewritten
    assert first.version.read_bytes() == fixture(PLATFORMS)


# --------------------------------------------------------------------------
# Monthly files: named by the listing, HEAD then GET
# --------------------------------------------------------------------------


def test_a_month_downloads_every_file_its_listing_names(raw, server):
    asked = serve_november(server)

    report = sync_month(raw)

    assert [(result.slot, result.status) for result in report.items] == [
        (f"archive:{MONTHLY}:{month_path(name).removeprefix('monthly/')}", "new")
        for name in NOVEMBER
    ]
    for name, result in zip(NOVEMBER, report.items, strict=True):
        assert result.version.read_bytes() == fixture(name)
        kind, stem = name.split("_")[2], name.removesuffix(".nc")
        label = result.version.parent.name
        assert result.version.relative_to(raw / VERSIONS).as_posix() == (
            f"monthly/{kind}/202611/{stem}/{label}/{name}"
        )
        # Each listed file is checked by HEAD, then downloaded by one GET.
        assert headed_then_got(requests_of(server, month_path(name)))
    assert {directory for directory, _ in asked} == {
        f"monthly/{kind}/202611" for kind in TYPES
    }


def test_a_file_the_listing_does_not_name_is_never_asked(raw, server):
    serve_november(server)
    serve_file(server, month_path(HEILIGENHAFEN), fixture(HEILIGENHAFEN))

    report = sync_month(raw)

    assert len(report.items) == len(NOVEMBER)
    assert requests_of(server, month_path(HEILIGENHAFEN)) == []
    assert not any(path.endswith(HEILIGENHAFEN) for path in stored(raw))


def test_the_stations_option_takes_only_that_platforms_files(raw, server):
    serve_november(server)

    report = sync_month(raw, stations=["CMEMS-Drogden"])

    assert [(result.slot, result.status) for result in report.items] == [
        (f"archive:{MONTHLY}:TG/202611/{DROGDEN}", "new")
    ]
    # DrogdenCU is another platform, though its code begins with Drogden's.
    assert [name for name in NOVEMBER if requests_of(server, month_path(name))] == [
        DROGDEN
    ]


def test_a_listing_of_two_pages_names_the_files_of_both(raw, server):
    first, last = fixture("listing_truncated.xml"), fixture("listing_final.xml")
    (token,) = re.findall(
        rb"<NextContinuationToken>(.*?)</NextContinuationToken>", first
    )
    asked = serve_listings(server, {"monthly/TG/202611": [first, last]})
    head = server.head(url__regex=rf"^{re.escape(BASE)}monthly/TG/202611/.*\.nc$").mock(
        return_value=httpx.Response(200, headers=SIGNAL)
    )

    plan = check_month(raw)

    assert [(name_of(item), item.status) for item in plan.items] == [
        ("BO_TS_TG_Drogden_202611.nc", "missing"),
        ("BO_TS_TG_E4BronSodertalje_202611.nc", "missing"),
        ("NO_TS_TG_WittowerFaehreTG_202611.nc", "missing"),
        ("NO_TS_TG_WolgastTG_202611.nc", "missing"),
    ]
    assert tokens(asked, "monthly/TG/202611") == [None, token.decode()]
    assert head.call_count == 4


def test_bytes_that_are_no_netcdf_file_are_refused_and_nothing_is_written(raw, server):
    serve_listings(server, {"monthly/TG/202611": [DROGDEN]})
    serve_file(server, month_path(DROGDEN), b"<html>maintenance</html>")

    (result,) = sync_month(raw).items

    assert (result.status, result.version, result.error_code) == (
        "failed",
        None,
        "data_error",
    )
    assert not (raw / VERSIONS).exists()
    (item,) = check_month(raw).items
    assert item.status == "missing"


@pytest.mark.parametrize(
    ("years", "months", "directories"),
    [
        ([2027], [1], []),
        ([2026], [12], [f"monthly/{kind}/202612" for kind in TYPES]),
    ],
    ids=["month_to_come", "month_begun_today"],
)
def test_only_months_begun_by_today_are_listed(raw, server, years, months, directories):
    asked = serve_listings(server, {})

    plan = check_store(raw, datasets=[MONTHLY], years=years, months=months)

    assert [directory for directory, _ in asked] == directories
    assert plan.items == ()


def test_a_year_before_2020_is_refused_before_any_request(raw, server):
    with pytest.raises(ObserwatorValidationError) as error:
        check_store(raw, datasets=[MONTHLY], years=[2019], months=[12])

    assert error.value.details.items() >= {"option": "years", "minimum": 2020}.items()
    assert not server.calls


def test_monthly_files_need_years(raw, server):
    with pytest.raises(ObserwatorValidationError) as error:
        sync_store(raw, datasets=[MONTHLY], months=[11])

    assert error.value.details == {"option": "years", "value": None}
    assert not server.calls


# --------------------------------------------------------------------------
# Check: listing and HEAD, no download
# --------------------------------------------------------------------------


def test_a_check_lists_and_heads_without_downloading(raw, server):
    asked = serve_november(server)

    plan = check_month(raw)

    assert [(name_of(item), item.status) for item in plan.items] == [
        (name, "missing") for name in NOVEMBER
    ]
    assert [requests_of(server, month_path(name)) for name in NOVEMBER] == [
        ["HEAD"]
    ] * len(NOVEMBER)
    assert len(asked) == len(TYPES)
    assert not (raw / VERSIONS).exists()


def test_a_synced_month_is_current_until_the_server_signals_a_new_file(raw, server):
    serve_november(server)
    synced = sync_month(raw).items

    plan = check_month(raw)

    assert [(item.status, item.local_path) for item in plan.items] == [
        ("current", result.version.relative_to(raw)) for result in synced
    ]
    serve_file(server, month_path(DROGDEN), fixture(DROGDEN), REWRITTEN)
    statuses = {name_of(item): item.status for item in check_month(raw).items}
    assert statuses == {
        DROGDEN: "newer",
        DROGDEN_CU: "current",
        BUOY: "current",
        ADCP: "current",
    }


# --------------------------------------------------------------------------
# History: a record kept once
# --------------------------------------------------------------------------


def serve_record(router, content):
    """The listing of ``history/`` naming Drogden's record, and the record; the listings."""
    asked = serve_listings(router, {"history/TG": [RECORD.rpartition("/")[2]]})
    serve_file(router, RECORD, content)
    return asked


def test_a_record_needs_no_years_and_keeps_its_period_in_the_sidecar(
    raw, server, tmp_path
):
    content = record_file(tmp_path / "record.nc")
    asked = serve_record(server, content)

    (result,) = sync_store(raw, datasets=[HISTORY]).items

    assert (result.slot, result.status) == (
        f"archive:{HISTORY}:TG/BO_TS_TG_Drogden.nc",
        "new",
    )
    assert result.version.read_bytes() == content
    assert sidecar(result.version)["extra"]["cmems"] == {
        "period": ["2019-12-30", "2020-01-01"]
    }
    assert [directory for directory, _ in asked] == [
        f"history/{kind}" for kind in TYPES
    ]


def test_a_stored_record_stays_current_whatever_the_server_says(raw, server, tmp_path):
    serve_record(server, record_file(tmp_path / "record.nc"))
    (kept,) = sync_store(raw, datasets=[HISTORY]).items
    # The product rewrites the record a month later: a new signal, new bytes.
    rewritten = record_file(tmp_path / "rewritten.nc", first=date(2019, 12, 1))
    serve_file(server, RECORD, rewritten, REWRITTEN)
    before = len(server.calls)

    (item,) = check_store(raw, datasets=[HISTORY]).items
    (again,) = sync_store(raw, datasets=[HISTORY]).items

    assert (item.status, item.local_path) == ("current", kept.version.relative_to(raw))
    assert (again.status, again.version) == ("unchanged", kept.version)
    assert requests_of(server, RECORD, before) == []


def test_force_downloads_a_stored_record_again(raw, server, tmp_path):
    serve_record(server, record_file(tmp_path / "record.nc"))
    (kept,) = sync_store(raw, datasets=[HISTORY]).items
    rewritten = record_file(tmp_path / "rewritten.nc", first=date(2019, 12, 1))
    serve_file(server, RECORD, rewritten, REWRITTEN)
    before = len(server.calls)

    (forced,) = sync_store(raw, datasets=[HISTORY], force=True).items

    assert forced.status == "new"
    assert forced.version.read_bytes() == rewritten
    assert sidecar(forced.version)["extra"]["cmems"] == {
        "period": ["2019-12-01", "2019-12-03"]
    }
    assert requests_of(server, RECORD, before).count("GET") == 1
    # A version is never overwritten: the record first stored is still there.
    assert forced.version != kept.version
    assert kept.version.read_bytes() != rewritten


# --------------------------------------------------------------------------
# Latest: the last 31 days
# --------------------------------------------------------------------------


def test_latest_lists_only_the_days_within_the_last_31(raw, server):
    asked = serve_listings(server, {})

    check_store(raw, datasets=[LATEST], years=[2026], months=[10, 11, 12])

    days = [f"latest/202611{day:02d}" for day in range(5, 31)]
    days += [f"latest/202612{day:02d}" for day in range(1, 7)]
    assert [directory for directory, _ in asked] == days


def test_a_listed_day_of_latest_is_downloaded(raw, server):
    name = "BO_TS_TG_Drogden_20261205.nc"
    serve_listings(server, {"latest/20261205": [name]})
    serve_file(server, f"latest/20261205/{name}", fixture(DROGDEN))

    report = sync_store(raw, datasets=[LATEST], years=[2026], months=[12])

    assert [(result.slot, result.status) for result in report.items] == [
        (f"archive:{LATEST}:20261205/{name}", "new")
    ]
    assert headed_then_got(requests_of(server, f"latest/20261205/{name}"))
    assert report.items[0].version.read_bytes() == fixture(DROGDEN)
