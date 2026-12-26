"""
The adapter of Copernicus Marine (provider ``CMEMS``, ADR-047), offline.

The files are the fixtures of ``tests/fixtures/cmems`` (`tests.unit.test_parsing_cmems`
describes them); S3's listings and files of ``current read`` are served by respx, the
clock of the run (`obserwator.fetch._clock`) is a fake one. The catalog is built
through `obserwator.store.build_catalog` from a raw root the writer filled.
"""

import json
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, quote, urlsplit

import httpx
import pytest
import respx

from obserwator import fetch, run_command
from obserwator.datasets import (
    CMEMS_BUCKET,
    _archive_from_path,
    archive_files,
    get_dataset,
)
from obserwator.exceptions import ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.providers.base import CurrentValue, SeriesContext
from obserwator.providers.eu.cmems import ADAPTER
from obserwator.store import (
    build_catalog,
    build_series,
    init_store,
    read_catalog,
    read_series,
    write_archive,
)
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_cmems import (
    ADCP,
    BUOY,
    CM,
    DROGDEN,
    DROGDEN_CU,
    HEILIGENHAFEN,
    NOVEMBER,
    PLATFORMS,
    fixture,
    listing,
)

NOW = datetime(2026, 12, 6, 10, tzinfo=UTC)
PRODUCT = (
    "INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032/"
    "cmems_obs-ins_bal_phybgcwav_mynrt_na_irr_202311"
)
BASE = f"{CMEMS_BUCKET}/native/"
MONTHLY = get_dataset("eu.cmems.monthly")
LATEST = get_dataset("eu.cmems.latest")
HISTORY = get_dataset("eu.cmems.history")
LIST = get_dataset("eu.cmems.platforms")
TYPES = ("TG", "MO", "AD", "RF")


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` and a state directory of the test's."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    return fake


def path_of(key, rest):
    return f"{PRODUCT}/{key}/{rest}"


def archive_of(descriptor, rest):
    archive = ADAPTER.archive_from_path(descriptor, path_of(descriptor.slug[6:], rest))
    assert archive is not None
    return archive


# --------------------------------------------------------------------------
# Files by their paths
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("descriptor", "rest", "expected"),
    [
        (
            MONTHLY,
            "TG/202611/BO_TS_TG_Drogden_202611.nc",
            (2026, 11, "TG", "calendar", date(2026, 11, 1), date(2026, 11, 30)),
        ),
        (
            MONTHLY,
            "AD/202402/NO_PR_AD_6600024_202402.nc",
            (2024, 2, "AD", "calendar", date(2024, 2, 1), date(2024, 2, 29)),
        ),
        (
            MONTHLY,
            "MO/202612/BO_TS_MO_DrogdenCU_202612.nc",
            (2026, 12, "MO", "calendar", date(2026, 12, 1), date(2026, 12, 31)),
        ),
        (
            LATEST,
            "20261205/BO_TS_TG_Drogden_20261205.nc",
            (2026, 12, "TG", "calendar", date(2026, 12, 5), date(2026, 12, 5)),
        ),
        (HISTORY, "RF/NO_TS_RF_Flaksvatn.nc", (None, None, "RF", "none", None, None)),
    ],
    ids=["monthly", "leap_february", "december", "latest", "history"],
)
def test_a_files_path_names_its_period_type_and_station(descriptor, rest, expected):
    archive = archive_of(descriptor, rest)

    assert (
        archive.year,
        archive.month,
        archive.param,
        archive.year_type,
        archive.period_start,
        archive.period_end,
    ) == expected
    name = rest.rpartition("/")[2]
    platform = name.split("_")[3].removesuffix(".nc")
    assert archive.station_code == f"CMEMS-{platform}"
    assert archive.dataset == descriptor.key
    assert archive.url == f"{BASE}{quote(archive.server_path)}"
    # The registry's lookup by path gives the same file back.
    assert _archive_from_path(descriptor.key, archive.server_path) == archive


@pytest.mark.parametrize(
    ("descriptor", "rest"),
    [
        (MONTHLY, "MO/202611/BO_TS_TG_Drogden_202611.nc"),  # another type's directory
        (MONTHLY, "TG/202610/BO_TS_TG_Drogden_202611.nc"),  # another month's
        (MONTHLY, "TG/202611/BO_TS_TG_Drogden_20261105.nc"),  # a day's file
        (MONTHLY, "TG/202611/BO_TS_TG_Drogden.nc"),  # a record
        (MONTHLY, "TG/202613/BO_TS_TG_Drogden_202613.nc"),  # no month
        (MONTHLY, "FB/202611/BO_TS_FB_Ale_202611.nc"),  # a ferrybox moves
        (MONTHLY, "TG/202611/BO_TS_TG_Drogden_202611.nc.md5"),
        (MONTHLY, "TG/BO_TS_TG_Drogden_202611.nc"),
        (LATEST, "20261205/BO_TS_TG_Drogden_20261204.nc"),  # another day's
        (LATEST, "20261205/BO_TS_TG_Drogden_202612.nc"),  # a month's
        (LATEST, "20261232/BO_TS_TG_Drogden_20261232.nc"),  # no day
        (HISTORY, "TG/BO_TS_TG_Drogden_202611.nc"),  # a month in the records
        (HISTORY, "MO/BO_TS_TG_Drogden.nc"),  # another type's directory
    ],
)
def test_a_path_of_no_file_of_the_collection_is_none(descriptor, rest):
    assert (
        ADAPTER.archive_from_path(descriptor, path_of(descriptor.slug[6:], rest))
        is None
    )


def test_a_path_outside_the_collection_or_of_another_dataset_is_none():
    name = "TG/202611/BO_TS_TG_Drogden_202611.nc"

    assert ADAPTER.archive_from_path(MONTHLY, f"{PRODUCT}/latest/{name}") is None
    assert ADAPTER.archive_from_path(MONTHLY, f"other/monthly/{name}") is None
    assert ADAPTER.archive_from_path(LIST, path_of("monthly", name)) is None


def test_the_collections_files_are_named_by_the_listing_not_offline():
    with pytest.raises(ObserwatorValidationError) as error:
        archive_files(MONTHLY.key, years=2026, months=11, stations=None)

    assert error.value.details == {
        "option": "dataset",
        "value": MONTHLY.key,
        "reason": "listing",
    }


# --------------------------------------------------------------------------
# The directories of a selection
# --------------------------------------------------------------------------


def test_the_monthly_directories_run_from_2020_to_the_month_begun_by_today():
    found = ADAPTER.folders(MONTHLY, [2019, 2020], today=date(2020, 3, 15))

    assert found == [
        f"{PRODUCT}/monthly/{kind}/2020{month:02d}"
        for month in (1, 2, 3)
        for kind in TYPES
    ]


def test_the_monthly_directories_follow_the_months_chosen():
    found = ADAPTER.folders(MONTHLY, [2026], months=[11, 12], today=date(2026, 12, 1))

    assert found == [
        f"{PRODUCT}/monthly/{kind}/{month}"
        for month in ("202611", "202612")
        for kind in TYPES
    ]
    assert ADAPTER.folders(MONTHLY, [2027], today=date(2026, 12, 6)) == []


def test_the_latest_directories_are_the_days_of_the_last_31():
    found = ADAPTER.folders(LATEST, [2026], months=[10, 11, 12])

    first = NOW.date() - timedelta(days=31)
    days = (NOW.date() - first).days + 1
    assert found == [
        f"{PRODUCT}/latest/{first + timedelta(days=step):%Y%m%d}"
        for step in range(days)
    ]
    assert found[0].endswith("/20261105") and found[-1].endswith("/20261206")


def test_the_records_are_one_directory_a_type_whatever_the_selection():
    expected = [f"{PRODUCT}/history/{kind}" for kind in TYPES]

    assert ADAPTER.folders(HISTORY, []) == expected
    assert ADAPTER.folders(HISTORY, [1990], months=[1]) == expected


# --------------------------------------------------------------------------
# What a series reads
# --------------------------------------------------------------------------


def test_a_record_gives_a_series_its_days_before_2020_and_an_hour():
    record = archive_of(HISTORY, "TG/BO_TS_TG_Drogden.nc")

    def held(period):
        return ADAPTER.held_period(record, {"extra": {"cmems": {"period": period}}})

    assert held(["2015-03-01", "2026-11-30"]) == (date(2015, 3, 1), date(2020, 1, 1))
    assert held(["1998-01-01", "2003-06-30"]) == (date(1998, 1, 1), date(2003, 6, 30))
    # A record without its period (or with an unreadable one) may hold any day.
    every = (date(1860, 1, 1), date(2020, 1, 1))
    assert ADAPTER.held_period(record) == every
    assert ADAPTER.held_period(record, {"extra": None}) == every
    assert held(["2015-03-01"]) == every
    assert held(["March 2015", "2026-11-30"]) == every


def test_a_month_gives_its_days_and_the_next_first_hour_a_day_its_own():
    month = archive_of(MONTHLY, "TG/202611/BO_TS_TG_Drogden_202611.nc")
    day = archive_of(LATEST, "20261205/BO_TS_TG_Drogden_20261205.nc")

    # A record of 23:55 on the last day is of the next day's first hour (ADR-060).
    assert ADAPTER.held_period(month) == (NOVEMBER[0], date(2026, 12, 1))
    assert ADAPTER.before_month(month, date(2026, 12, 1))
    assert not ADAPTER.before_month(month, date(2026, 11, 1))
    assert ADAPTER.held_period(day) == (date(2026, 12, 5), date(2026, 12, 5))


@pytest.mark.parametrize(
    ("series", "reads"),
    [
        ("eu.cmems.tide_gauge_hourly", {"TG"}),
        ("eu.cmems.mooring_hourly", {"MO"}),
        ("eu.cmems.wind_hourly", {"TG", "MO", "AD", "RF"}),
        ("eu.cmems.mooring_profiles", {"MO"}),
        ("eu.cmems.adcp_profiles", {"AD"}),
    ],
)
def test_a_series_reads_the_months_and_records_of_its_type(series, reads):
    descriptor = get_dataset(series)
    files = {
        (kind, collection.key): archive
        for kind, name in (
            ("TG", "BO_TS_TG_Drogden"),
            ("MO", "BO_TS_MO_DrogdenCU"),
            ("AD", "NO_PR_AD_6600024"),
            ("RF", "NO_TS_RF_Flaksvatn"),
        )
        for collection, archive in (
            (MONTHLY, archive_of(MONTHLY, f"{kind}/202611/{name}_202611.nc")),
            (HISTORY, archive_of(HISTORY, f"{kind}/{name}.nc")),
            (LATEST, archive_of(LATEST, f"20261205/{name}_20261205.nc")),
        )
    }

    read = {
        key
        for key, archive in files.items()
        if ADAPTER.series_reads(descriptor, archive)
    }

    assert read == {(kind, key) for kind in reads for key in (MONTHLY.key, HISTORY.key)}


def test_the_hours_of_a_month_are_full_hours_of_its_station(tmp_path):
    archive = archive_of(MONTHLY, f"TG/202611/{DROGDEN}")

    found = list(
        ADAPTER.hourly_points(
            archive, fixture(DROGDEN), context=SeriesContext(month=NOVEMBER)
        )
    )

    ((station, variable, points),) = found
    assert (station, variable) == ("CMEMS-Drogden", "sea_level")
    assert points[0] == ("2026-11-01T00:00:00+00:00", 0.27)
    assert len(points) == 72
    for moment, value in points:
        hour = datetime.fromisoformat(moment)
        assert (hour.minute, hour.second, hour.utcoffset()) == (0, 0, timedelta(0))
        assert isinstance(value, float)


def test_a_month_holding_only_profiles_gives_no_hours():
    archive = archive_of(MONTHLY, f"MO/202611/{DROGDEN_CU}")

    assert list(ADAPTER.hourly_points(archive, fixture(DROGDEN_CU))) == []


def test_the_hours_of_a_stored_file_are_read_in_place(tmp_path):
    archive = archive_of(MONTHLY, f"MO/202611/{HEILIGENHAFEN}")
    path = tmp_path / HEILIGENHAFEN
    path.write_bytes(fixture(HEILIGENHAFEN))

    in_place = list(
        ADAPTER.hourly_points(
            archive, b"", context=SeriesContext(month=NOVEMBER, file=path)
        )
    )

    assert in_place == list(
        ADAPTER.hourly_points(
            archive, fixture(HEILIGENHAFEN), context=SeriesContext(month=NOVEMBER)
        )
    )
    assert in_place[0][:2] == ("CMEMS-Heiligenhafen", "T")


def test_a_tide_gauges_month_is_an_hourly_series_with_line_cm(tmp_path):
    raw = init_store(tmp_path / "raw").root
    store(raw, archive_of(MONTHLY, f"TG/202611/{DROGDEN}"), fixture(DROGDEN))
    data = tmp_path / "data"

    report = build_series(
        data,
        raw_root=raw,
        dataset="eu.cmems.tide_gauge_hourly",
        start=date(2026, 11, 1),
        end=date(2026, 11, 30),
    )

    assert report.status == "new" and report.version is not None
    assert report.version.parent.parent.name == "2026-11"
    assert json.loads(report.version.read_text(encoding="utf-8"))["attribution"] == [CM]
    records = list(
        read_series(
            root=data, dataset="eu.cmems.tide_gauge_hourly", station="CMEMS-Drogden"
        )
    )
    # Every hour of the station's span; the file's 72 hours carry a value.
    valued = [item for item in records if item.measurements["sea_level"].value]
    assert len(valued) == 72
    first = records[0]
    assert first.time == datetime(2026, 11, 1, tzinfo=UTC)
    sea_level = first.measurements["sea_level"]
    assert (sea_level.value, sea_level.flag, sea_level.tier) == (
        0.27,
        "value",
        "operational",
    )


# --------------------------------------------------------------------------
# current read: one platform's day of latest/
# --------------------------------------------------------------------------


def latest_dir(day):
    return f"{PRODUCT}/latest/{day:%Y%m%d}"


def serve_latest(router, days):
    """
    Answer the listings of ``latest/`` from ``days`` ({day: {name: bytes}}), a day not
    named empty, and the GET of each file; the file routes by name.
    """

    def answer(request):
        query = parse_qs(urlsplit(str(request.url)).query)
        directory = query["prefix"][0].removeprefix("native/").rstrip("/")
        for day, files in days.items():
            if directory == latest_dir(day):
                rows = [
                    (name, len(body), '"etag"', "2026-12-06T05:42:00.000Z")
                    for name, body in files.items()
                ]
                return httpx.Response(200, content=listing(directory, rows))
        return httpx.Response(200, content=listing(directory, []))

    listings = router.get(url__startswith=f"{CMEMS_BUCKET}?").mock(side_effect=answer)
    routes = {}
    for day, files in days.items():
        for name, body in files.items():
            url = f"{BASE}{latest_dir(day)}/{name}"
            routes[name] = router.get(url).respond(content=body)
    return listings, routes


def asked_directories(route):
    return [
        parse_qs(urlsplit(str(call.request.url)).query)["prefix"][0]
        for call in route.calls
    ]


def test_current_values_read_todays_directory_of_the_station():
    today = NOW.date()
    with respx.mock(assert_all_called=False) as router:
        listings, routes = serve_latest(
            router,
            {
                today: {
                    "BO_TS_TG_Drogden_20261206.nc": fixture(DROGDEN),
                    "NO_TS_MO_6600367_20261206.nc": fixture(BUOY),
                }
            },
        )
        found = ADAPTER.current_values(
            "sea",
            station="CMEMS-Drogden",
            variables=frozenset({"sea_level", "T"}),
            timeout=5.0,
        )

    assert found == [
        CurrentValue(
            "CMEMS-Drogden",
            "sea_level",
            0.27,
            datetime(2026, 11, 3, 23, 50, tzinfo=UTC),
        )
    ]
    assert asked_directories(listings) == [f"native/{latest_dir(today)}/"]
    assert routes["BO_TS_TG_Drogden_20261206.nc"].call_count == 1
    assert routes["NO_TS_MO_6600367_20261206.nc"].call_count == 0


def test_current_values_fall_back_to_yesterdays_directory():
    yesterday = NOW.date() - timedelta(days=1)
    with respx.mock(assert_all_called=False) as router:
        listings, _ = serve_latest(
            router, {yesterday: {"NO_TS_MO_6600367_20261205.nc": fixture(BUOY)}}
        )
        found = ADAPTER.current_values(
            "sea",
            station="CMEMS-6600367",
            variables=frozenset({"T", "wave_height"}),
            timeout=5.0,
        )

    late = datetime(2026, 11, 11, 17, 30, tzinfo=UTC)
    assert found == [
        CurrentValue("CMEMS-6600367", "T", 10.55, late),
        CurrentValue("CMEMS-6600367", "wave_height", 0.33, late),
    ]
    assert asked_directories(listings) == [
        f"native/{latest_dir(NOW.date())}/",
        f"native/{latest_dir(yesterday)}/",
    ]


def test_current_values_of_a_platform_of_profiles_are_none():
    with respx.mock(assert_all_called=False) as router:
        serve_latest(
            router, {NOW.date(): {"NO_PR_AD_6600024_20261206.nc": fixture(ADCP)}}
        )
        found = ADAPTER.current_values(
            "sea",
            station="CMEMS-6600024",
            variables=frozenset({"current_speed", "current_north"}),
            timeout=5.0,
        )

    assert found == []


def test_current_values_need_a_station_and_ask_nothing_without_one():
    with respx.mock(assert_all_called=False) as router:
        found = ADAPTER.current_values(
            "sea", station=None, variables=frozenset({"sea_level"}), timeout=5.0
        )

    assert found == []
    assert not router.calls


def test_current_urls_are_the_listings_of_today_and_yesterday():
    urls = ADAPTER.current_urls("sea", station="CMEMS-Drogden")

    assert [parse_qs(urlsplit(url).query)["prefix"][0] for url in urls] == [
        f"native/{PRODUCT}/latest/20261206/",
        f"native/{PRODUCT}/latest/20261205/",
    ]
    assert ADAPTER.current_urls("hydro", station=None) == []


def test_the_command_current_read_answers_a_platforms_values_and_captures_nothing(
    tmp_path,
):
    with respx.mock(assert_all_called=False) as router:
        serve_latest(
            router, {NOW.date(): {"BO_TS_TG_Drogden_20261206.nc": fixture(DROGDEN)}}
        )
        envelope = run_command(
            "current read",
            options={"provider": "CMEMS", "kind": "sea", "station": "CMEMS-Drogden"},
        )

    document = envelope.to_json()
    assert (document["status"], document["attribution"]) == ("ok", [CM])
    result = document["result"]
    assert isinstance(result, dict)
    assert result["rows"] == [
        {
            "provider": "CMEMS",
            "station": "CMEMS-Drogden",
            "station_code": "CMEMS-Drogden",
            "variable": "sea_level",
            "value": 0.27,
            "unit": "m",
            "time": "2026-11-03T23:50:00Z",
            "flag": "value",
            "tier": "operational",
        }
    ]
    # The monthly files keep the same values: no answer goes to the capture spool.
    assert not list((tmp_path / "state").rglob("*.json*"))


# --------------------------------------------------------------------------
# The station catalog
# --------------------------------------------------------------------------


def store(raw, archive, data, **extra):
    response = DownloadResult(data, archive.url, None, None, len(data), **extra)
    return write_archive(raw, archive=archive, response=response)


@pytest.fixture
def raw(tmp_path):
    """A raw root of the fixture list and the fixture files, each its month's."""
    root = init_store(tmp_path / "raw").root
    listed = ADAPTER.station_file(LIST, "index_platform.txt")
    assert listed is not None
    store(root, listed, fixture(PLATFORMS))
    for kind, name in (
        ("TG", DROGDEN),
        ("MO", DROGDEN_CU),
        ("MO", BUOY),
        ("MO", HEILIGENHAFEN),
        ("AD", ADCP),
    ):
        store(root, archive_of(MONTHLY, f"{kind}/202611/{name}"), fixture(name))
    return root


def test_the_catalog_holds_every_fixed_platform_of_the_list(raw, tmp_path):
    data = tmp_path / "data"

    report = build_catalog(data, raw_root=raw, provider="CMEMS")

    assert (report.status, report.station_count, report.without_location) == (
        "new",
        8,
        0,
    )
    stations = {
        item.station_code: item for item in read_catalog(root=data, provider="CMEMS")
    }
    # Every fixed platform, an ended one too; no ferrybox, no CTD cast.
    assert list(stations) == [
        "CMEMS-1000044",
        "CMEMS-6600024",
        "CMEMS-6600367",
        "CMEMS-Ahus",
        "CMEMS-Drogden",
        "CMEMS-DrogdenCU",
        "CMEMS-Flaksvatn",
        "CMEMS-Heiligenhafen",
    ]
    assert {item.properties["kind"] for item in stations.values()} == {"sea"}
    # No border checks a platform at sea or in Norway: the list places each one.
    assert {
        (item.properties["location_source"], item.properties["location_missing_reason"])
        for item in stations.values()
    } == {("eu.cmems.platforms", None)}
    assert stations["CMEMS-Flaksvatn"].geometry == (8.202, 58.329)
    ended = stations["CMEMS-Ahus"].properties
    assert (ended["active"], ended["name"]) == (False, "Ahus")
    assert stations["CMEMS-Drogden"].properties["active"] is True


def test_the_catalog_describes_each_platform_by_its_list_and_files(raw, tmp_path):
    data = tmp_path / "data"
    build_catalog(data, raw_root=raw, provider="CMEMS")

    stations = {
        item.station_code: item for item in read_catalog(root=data, provider="CMEMS")
    }

    gauge = stations["CMEMS-Drogden"].properties
    assert gauge["name"] == "Drogden"
    assert gauge["platform"] == {
        "platform_code": "Drogden",
        "types": "TG",
        "institution": "DMI",
        "institution_edmo_code": "469",
        "wmo_platform_code": None,
        "data_source": "BO_TS_TG_Drogden_202611",
        "parameters": "LATITUDE LONGITUDE DEPH STATION SLEV",
        "last_observation": "2026-12-06T02:46:44Z",
        "data_mode": "R",
        "sea_level_datum": "BSCD2000(DVR90)",
        "levels": {"sea_level": "0"},
    }
    meter = stations["CMEMS-DrogdenCU"].properties
    # The file names the platform: DrogdenCU is GEOMETOC's meter at Drogden.
    assert meter["name"] == "Drogden"
    assert meter["platform"]["levels"] == {
        "T": "1 2 5 11",
        "salinity": "1 5 11",
        "current_speed": "2.3 3.3 4.3 5.3 6.3 7.3 8.3 9.3",
        "current_direction": "2.3 3.3 4.3 5.3 6.3 7.3 8.3 9.3",
    }
    assert meter["platform"]["sea_level_datum"] is None
    buoy = stations["CMEMS-6600367"].properties
    assert (buoy["name"], buoy["platform"]["levels"]["T"]) == (
        "Buoy Darsser Schwelle1",
        "0.5",
    )
    # A blank platform_name leaves the platform's code; a platform without a stored
    # file has what the list says.
    assert stations["CMEMS-Heiligenhafen"].properties["name"] == "Heiligenhafen"
    river = stations["CMEMS-Flaksvatn"].properties["platform"]
    assert (river["types"], river["levels"], river["data_mode"]) == ("RF", {}, None)


def test_the_catalog_carries_cm_and_no_border_line(raw, tmp_path):
    data = tmp_path / "data"

    report = build_catalog(data, raw_root=raw, provider="CMEMS")

    document = report.version.read_text(encoding="utf-8")
    body = json.loads(document)
    assert set(body) == {"type", "features", "attribution"}
    assert body["attribution"] == [CM]
    assert "PRG" not in document and "ČÚZK" not in document
