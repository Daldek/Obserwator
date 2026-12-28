"""Offline scenarios for the versioned station catalog (recorded HTTP only)."""

import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path, PureWindowsPath

import httpx
import pytest
import respx

from obserwator import run_command
from obserwator.attribution import attribution
from obserwator.datasets import archive_files, station_source_files
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.fetch import DownloadResult
from obserwator.messages import message
from obserwator.store import (
    build_series,
    catalog,
    export_stations,
    init_store,
    read_station,
    read_station_list,
    sync_store,
    write_archive,
)
from obserwator.store.catalog import build_catalog, check_catalog
from obserwator.store.served import shown_lines
from obserwator.store.snapshot import read_snapshot
from obserwator.testing import build_camels_archive, camels_releases
from tests.unit.test_provider_camels import stored_release

FIXTURES = Path(__file__).parents[1] / "fixtures" / "store"
RECORDINGS = {
    item["case"]: item
    for item in json.loads((FIXTURES / "recordings.json").read_text(encoding="utf-8"))[
        "interactions"
    ]
}
HYDRO_LIST, METEO_LIST = station_source_files()
HYDRO_CSV = (FIXTURES / "archives" / HYDRO_LIST.server_path).read_bytes()
METEO_CSV = (FIXTURES / "archives" / METEO_LIST.server_path).read_bytes()
LIST_HEADERS = {"ETag": '"list-v1"', "Last-Modified": "Sat, 17 Oct 2026 12:00:00 GMT"}
# The station sources of the IMGW-PIB catalog, which store sync puts into the store.
IMGW_SOURCES = (
    "pl.imgw.hydro_stations",
    "pl.imgw.meteo_stations",
    "pl.imgw.hydro_now",
    "pl.imgw.meteo_now",
)
PROPERTIES = {
    "station_code",
    "kind",
    "meteo_kind",
    "name",
    "river",
    "hydrographic_code",
    "river_order",
    "location_source",
    "location_uncertainty_m",
    "location_missing_reason",
    "active",
    "established_year",
    "gauge_zero_m",
    "gauge_zero_datum",
    "gauge_zero_vertical_crs",
    "river_km",
    "catchment_area_km2",
    "elevation_m",
    "province",
    "district",
    "warning_level_cm",
    "alarm_level_cm",
    "absolute_min_level_cm",
    "absolute_min_level_dates",
    "absolute_max_level_cm",
    "absolute_max_level_dates",
    "details_source",
}


def cp1250(*rows: str) -> bytes:
    return ("\r\n".join(rows) + "\r\n").encode("cp1250")


def mock_sources(
    router,
    *,
    hydro_csv=HYDRO_CSV,
    meteo_csv=METEO_CSV,
    hydro_api=None,
    meteo_api=None,
    list_headers=LIST_HEADERS,
):
    """Register recorded station sources (list GET/HEAD, current-data API GET)."""
    routes = {}
    for name, archive, body in (
        ("hydro", HYDRO_LIST, hydro_csv),
        ("meteo", METEO_LIST, meteo_csv),
    ):
        routes[f"{name}_get"] = router.get(archive.url).mock(
            return_value=httpx.Response(200, content=body, headers=list_headers)
        )
        routes[f"{name}_head"] = router.head(archive.url).mock(
            return_value=httpx.Response(200, headers=list_headers)
        )
    for name, case, override in (
        ("hydro", "hydro_current", hydro_api),
        ("meteo", "meteo_current", meteo_api),
    ):
        entry = RECORDINGS[case]
        routes[f"{name}_api"] = router.get(entry["url"]).mock(
            return_value=httpx.Response(
                200, json=entry["json"] if override is None else override
            )
        )
    return routes


def sync_sources(store, router, **overrides):
    """Put the recorded station sources into the store as ``store sync`` does."""
    routes = mock_sources(router, **overrides)
    report = sync_store(store, datasets=IMGW_SOURCES)
    assert [item.status for item in report.items if item.status == "failed"] == []
    return routes


DETAILS_RECORDINGS = {
    item["case"]: item
    for item in json.loads(
        (FIXTURES / "hydro_details_recordings.json").read_text(encoding="utf-8")
    )["interactions"]
}
DETAILS_DATASET = "pl.imgw.hydro_details"
DETAILS_URL = DETAILS_RECORDINGS["status_unknown"]["url"].split("?", 1)[0]
# Catalog properties taken from the station details of hydro.imgw.pl (ADR-021).
DETAILS_PROPERTIES = (
    "established_year",
    "gauge_zero_m",
    "gauge_zero_datum",
    "gauge_zero_vertical_crs",
    "river_km",
    "catchment_area_km2",
    "province",
    "district",
    "warning_level_cm",
    "alarm_level_cm",
    "absolute_min_level_cm",
    "absolute_min_level_dates",
    "absolute_max_level_cm",
    "absolute_max_level_dates",
    "details_source",
)


def details_answer(recorded, code, properties=None, **status):
    """A recorded station page re-keyed to ``code``, with fields replaced."""
    answer = copy.deepcopy(DETAILS_RECORDINGS[f"status_{recorded}"]["json"])
    answer["id"] = code
    answer["properties"].update(properties or {})
    answer["status"].update(name=code, **status)
    return answer


def details_answers(**status):
    """
    Station pages of hydro.imgw.pl by the code of the map, from the recordings.

    The fixture station lists hold fictional codes, so the recorded pages of
    Kłodzko and Świnoujście are re-keyed here (not in the shared recordings) to
    the fixture hydro stations 149190310 and 149190311; 149190312 gets the page
    of Warszawa-Bulwary without warning and alarm levels, with a gauge zero of 0
    (none) and its minimum's dates spread over lines. Warszawa-Bulwary keeps its
    own code, which no fixture list holds, and 999999999 is the recorded null
    answer of a code the backend does not know. ``status`` replaces fields of
    Kłodzko's ``status``.
    """
    return {
        "149190310": details_answer("150160180", "149190310", **status),
        "149190311": details_answer("153140010", "149190311"),
        "149190312": details_answer(
            "152210170",
            "149190312",
            properties={
                "waterGaugeZeroOrdinate": 0.0,
                "minimumStateDate": "2025-09-02,\n 2025-09-03,  2025-09-04, 2025-09-05 ",
            },
            warningValue=None,
            alarmValue=None,
        ),
        "152210170": DETAILS_RECORDINGS["status_152210170"]["json"],
        "999999999": DETAILS_RECORDINGS["status_unknown"]["json"],
    }


def sync_details(store, router, answers=None):
    """Put the station details of hydro.imgw.pl into the store as ``store sync`` does."""
    answers = details_answers() if answers is None else answers
    recorded = DETAILS_RECORDINGS["map"]
    template = recorded["json"]["stations"][0]
    stations = [{**template, "id": code} for code in answers]
    router.get(recorded["url"]).mock(
        return_value=httpx.Response(
            200, json={**recorded["json"], "stations": stations}
        )
    )
    for code, answer in answers.items():
        # ``json=None`` would send no body: the recorded null is the body "null".
        router.get(f"{DETAILS_URL}?id={code}").mock(
            return_value=httpx.Response(
                200,
                content=json.dumps(answer).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
        )
    report = sync_store(store, datasets=[DETAILS_DATASET])
    assert [item.status for item in report.items] == ["new"], report.items
    return report.items[0].version


def source_actions(plan):
    """Status of each station-source action of a catalog plan, by source name."""
    return {
        action.detail.split(":", 1)[0].removeprefix("source "): action.status
        for action in plan.actions
        if action.detail.startswith("source ")
    }


def features(report):
    document = json.loads(report.version.read_text(encoding="utf-8"))
    return {feature["id"]: feature for feature in document["features"]}


def tree(root: Path):
    return {
        path.relative_to(root).as_posix(): (
            path.stat().st_mtime_ns,
            path.read_bytes() if path.is_file() else None,
        )
        for path in sorted(root.rglob("*"))
    }


@pytest.fixture
def store(tmp_path):
    """The raw root: station sources and archives."""
    return init_store(tmp_path / "store")


@pytest.fixture
def data(tmp_path):
    """The data root the builders write series and catalogs to."""
    return init_store(tmp_path / "data", kind="data")


def sync_statuses(report):
    """Status of each item of a sync report, by dataset key."""
    return {item.slot.split(":")[1]: item.status for item in report.items}


def test_failed_source_fails_its_sync_item_and_all_codes_are_kept(store, data):
    meteo_with_history = METEO_CSV + cp1250('"250180460","ADAMOWICE","95414"')
    with respx.mock(assert_all_called=False) as router:
        routes = mock_sources(router, meteo_csv=meteo_with_history)
        routes["meteo_api"].mock(side_effect=httpx.ConnectError("brak sieci"))
        failed = sync_store(store, datasets=IMGW_SOURCES)
        # Only the item of the unreachable source fails; the others are stored.
        assert sync_statuses(failed) == {
            "pl.imgw.hydro_stations": "new",
            "pl.imgw.meteo_stations": "new",
            "pl.imgw.hydro_now": "new",
            "pl.imgw.meteo_now": "failed",
        }
        (item,) = [i for i in failed.items if i.status == "failed"]
        assert item.error_code == "source_unavailable"
        with pytest.raises(ObserwatorStoreError) as error:
            build_catalog(data, raw_root=store)
        assert error.value.details["datasets"] == ["pl.imgw.meteo_now"]
        assert not (data.root / "stations").exists()

        routes["meteo_api"].mock(
            return_value=httpx.Response(200, json=RECORDINGS["meteo_current"]["json"])
        )
        again = sync_store(store, datasets=IMGW_SOURCES)
        assert sync_statuses(again)["pl.imgw.meteo_now"] == "new"
        # The stored lists are current: they are not downloaded again.
        assert routes["hydro_get"].call_count == 1
        calls = router.calls.call_count
        report = build_catalog(data, raw_root=store)
        assert router.calls.call_count == calls  # the build makes no request

    found = features(report)
    assert list(found) == sorted(found)
    assert set(found) == {
        "123750000",
        "123760000",
        "149190310",
        "149190311",
        "149190312",
        "149190313",
        "250180460",
    }
    assert report.station_count == 7
    historical = found["250180460"]
    assert historical["geometry"] is None
    assert historical["properties"]["active"] is False
    assert historical["properties"]["kind"] == "meteo"
    assert historical["properties"]["name"] == "ADAMOWICE"
    api_only = found["149190313"]["properties"]
    assert api_only["name"] == "Poza krajem" and api_only["active"] is True
    assert report.without_location == sum(f["geometry"] is None for f in found.values())


def stored_lists(store, archive):
    stem = archive.server_path.rsplit(".", 1)[0]
    return sorted((store.root / "archives/versions").glob(f"{stem}/*/*.csv"))


def test_changed_station_list_is_synced_and_picked_up_by_the_next_build(store, data):
    with respx.mock(assert_all_called=False) as router:
        routes = sync_sources(store, router)
        first = build_catalog(data, raw_root=store)
        newer_csv = HYDRO_CSV + cp1250('"150000030","NOWA STACJA","Rzeka (1)","00020"')
        newer = {"ETag": '"list-v2"', "Last-Modified": "Mon, 19 Oct 2026 12:00:00 GMT"}
        routes["hydro_head"].mock(return_value=httpx.Response(200, headers=newer))
        routes["hydro_get"].mock(
            return_value=httpx.Response(200, content=newer_csv, headers=newer)
        )
        # The meteo list exposes no comparable signal: downloaded, deduplicated by SHA.
        routes["meteo_head"].mock(return_value=httpx.Response(200))
        # New measurements with the same station metadata store no new version.
        measured = [
            {**row, "stan_wody": "231"} for row in RECORDINGS["hydro_current"]["json"]
        ]
        routes["hydro_api"].mock(return_value=httpx.Response(200, json=measured))
        # The catalog compares the store only: the server's new list is unseen.
        plan = check_catalog(data, raw_root=store)
        assert set(source_actions(plan).values()) == {"current"}
        synced = sync_store(store, datasets=IMGW_SOURCES)
        assert sync_statuses(synced) == {
            "pl.imgw.hydro_stations": "new",
            "pl.imgw.meteo_stations": "unchanged",
            "pl.imgw.hydro_now": "unchanged",
            "pl.imgw.meteo_now": "unchanged",
        }
        stale = check_catalog(data, raw_root=store)
        second = build_catalog(data, raw_root=store)
        plan = check_catalog(data, raw_root=store)
    assert source_actions(stale) == {
        "imgw_hydro_stations": "newer",
        "imgw_meteo_stations": "current",
        "api_hydro": "current",
        "api_meteo": "current",
        "hydro_details": "current",  # stored by neither side: nothing to pick up
        "meteo_details": "current",
    }
    assert stale.actions[-1].status == "newer"
    assert second.status == "new"
    assert "150000030" in features(second) and "150000030" not in features(first)
    assert set(source_actions(plan).values()) == {"current"}
    assert plan.actions[-1].status == "current" and plan.items == ()
    hydro_versions = stored_lists(store, HYDRO_LIST)
    assert len(hydro_versions) == 2 and hydro_versions[-1].read_bytes() == newer_csv
    assert len(stored_lists(store, METEO_LIST)) == 1
    sources = json.loads(
        second.version.with_name("stations.geojson.meta.json").read_text("utf-8")
    )["extra"]["catalog"]
    hydro_source = next(s for s in sources if s["source"] == "imgw_hydro_stations")
    assert hydro_source["sha256"] == hashlib.sha256(newer_csv).hexdigest()
    assert hydro_source["file"].startswith(
        "archives/versions/dane_hydrologiczne/lista_stacji_hydro/2026-10-19_"
    )


def test_code_only_in_static_file_is_kept_as_hydro_station(
    store, data, tmp_path, isolated_reference_dir
):
    static = isolated_reference_dir / "hydro_stations_locations.csv"
    static.write_text(
        "station_code,latitude,longitude\n150000099,50.0512,19.9512\n", encoding="utf-8"
    )
    user = tmp_path / "u.csv"
    user.write_text(
        "station_code,latitude,longitude,source\n150000098,50.0512,19.9512,a\n",
        encoding="utf-8",
    )
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        report = build_catalog(data, raw_root=store, user_locations=user)
    found = features(report)
    historical = found["150000099"]
    assert historical["geometry"]["coordinates"] == [19.9512, 50.0512]
    assert historical["properties"]["kind"] == "hydro"
    assert historical["properties"]["location_source"] == "static"
    assert historical["properties"]["active"] is False
    assert report.station_count == len(found)
    # The user file only fills locations: its unknown codes are reported, not added.
    assert "150000098" not in found
    assert any("150000098" in problem for problem in report.problems)


def test_user_file_source_column_is_optional(store, data, tmp_path):
    user = tmp_path / "u.csv"
    user.write_text(
        "station_code,latitude,longitude\n149190312,50.0512,19.9512\n",
        encoding="utf-8",
    )
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        report = build_catalog(data, raw_root=store, user_locations=user)
    located = features(report)["149190312"]
    assert located["geometry"]["coordinates"] == [19.9512, 50.0512]
    assert located["properties"]["location_source"] == "user"


@pytest.mark.parametrize(
    "static_text, user_text, option, hint",
    [
        (
            "id,X,Y\n149190312,19.9512,50.0512\n",
            None,
            None,
            "obserwator.reference_data",
        ),
        (
            None,
            "station_code,lon,lat,source\n149190312,19.9512,50.0512,a\n",
            "user_locations",
            "station_code,latitude,longitude[,source]",
        ),
    ],
    ids=["static_id_x_y", "user_lon_lat"],
)
def test_old_location_headers_are_rejected_before_the_sources_are_read(
    store, data, tmp_path, isolated_reference_dir, static_text, user_text, option, hint
):
    if static_text is not None:
        (isolated_reference_dir / "hydro_stations_locations.csv").write_text(
            static_text, encoding="utf-8"
        )
    user = None
    if user_text is not None:
        user = tmp_path / "u.csv"
        user.write_text(user_text, encoding="utf-8")
    before = tree(store.root), tree(data.root)
    with respx.mock as router:  # any request would fail the test
        with pytest.raises(ObserwatorValidationError) as error:
            build_catalog(data, raw_root=store, user_locations=user)
        assert not router.calls
    assert error.value.code == "validation_error"
    assert hint in error.value.detail
    assert error.value.details.get("option") == option
    assert (tree(store.root), tree(data.root)) == before


def put_monthly(store, data, codes, etag, *, shift=0):
    """Store ``mies_2024.zip`` holding one month of the given fictional stations."""
    (archive,) = archive_files("pl.imgw.hydro_monthly", years=[2024])
    rows = "".join(
        f"{code},Stacja Zamknięta,Rzeka Dawna,2024,4,{indicator},{level + shift},1.2,3.8,2\n"
        for code in codes
        for indicator, level in ((1, 142), (2, 151), (3, 164))
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("mies_2024.csv", rows.encode("cp1250"))
    content = buffer.getvalue()
    response = DownloadResult(
        content, archive.url, etag, "Sat, 17 Oct 2026 12:00:00 GMT", len(content)
    )
    write_archive(store, archive=archive, response=response)
    report = build_series(data, raw_root=store, dataset="pl.imgw.hydro_monthly")
    assert report.status == "new", report.problems
    return report.version


def series_action(plan):
    (action,) = [a for a in plan.actions if a.detail.startswith("series indexes")]
    return action.status


def test_code_only_in_series_index_is_kept_as_historical_station(
    store, data, isolated_reference_dir
):
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        empty = build_catalog(data, raw_root=store)
        version = put_monthly(store, data, ["149190310", "150000097"], '"m1"')
        assert series_action(check_catalog(data, raw_root=store)) == "newer"
        notices = []
        report = build_catalog(data, raw_root=store, on_notice=notices.append)
        assert series_action(check_catalog(data, raw_root=store)) == "current"
        # A new series version with the same station codes leaves the catalog as is.
        put_monthly(store, data, ["149190310", "150000097"], '"m2"', shift=5)
        again = build_catalog(data, raw_root=store)
    assert empty.from_series == 0 and "150000097" not in features(empty)
    assert report.status == "new" and report.from_series == 1
    found = features(report)
    assert set(found) == set(features(empty)) | {"150000097"}
    closed = found["150000097"]
    assert closed["geometry"] is None
    expected = {
        "kind": "hydro",
        "location_source": None,
        "location_missing_reason": "none",
        "active": False,
        "river": None,
    }
    assert {key: closed["properties"][key] for key in expected} == expected
    assert any(n.code == "series_station" and "150000097" in n.message for n in notices)
    meta = json.loads(
        report.version.with_name("stations.geojson.meta.json").read_text("utf-8")
    )
    (series,) = [e for e in meta["extra"]["catalog"] if e["source"] == "series"]
    assert series["dataset"] == "pl.imgw.hydro_monthly" and series["count"] == 2
    assert series["file"] == version.relative_to(data.root).as_posix()
    assert (again.status, again.version) == ("unchanged", report.version)
    assert again.from_series == 1


def put_meteo(store, data, dataset):
    """Store the January 2001 archive of a daily meteo dataset and build its series."""
    (archive,) = archive_files(dataset, years=[2001], months=[1])
    content = (FIXTURES / "archives" / archive.server_path).read_bytes()
    response = DownloadResult(
        content, archive.url, '"m1"', "Sat, 17 Oct 2026 12:00:00 GMT", len(content)
    )
    write_archive(store, archive=archive, response=response)
    report = build_series(data, raw_root=store, dataset=dataset)
    assert report.status == "new", report.problems


def test_meteo_kind_comes_from_the_climate_and_precipitation_series(store, data):
    meteo_csv = METEO_CSV + cp1250('"250180460","ADAMOWICE","95414"')
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router, meteo_csv=meteo_csv)
        before = build_catalog(data, raw_root=store)
        put_meteo(store, data, "pl.imgw.meteo_precip_daily")  # 123750000, 123760000
        assert series_action(check_catalog(data, raw_root=store)) == "newer"
        precipitation = build_catalog(data, raw_root=store)
        assert series_action(check_catalog(data, raw_root=store)) == "current"
        put_meteo(store, data, "pl.imgw.meteo_climate_daily")  # 123750000
        assert series_action(check_catalog(data, raw_root=store)) == "newer"
        climate = build_catalog(data, raw_root=store)

    def kinds(report, kind):
        return {
            code: feature["properties"]["meteo_kind"]
            for code, feature in features(report).items()
            if feature["properties"]["kind"] == kind
        }

    assert kinds(before, "meteo") == dict.fromkeys(
        ("123750000", "123760000", "250180460")
    )
    assert kinds(precipitation, "meteo") == {
        "123750000": "precipitation",
        "123760000": "precipitation",
        "250180460": None,
    }
    # A station in both series is a climate station; without a series it stays null.
    assert kinds(climate, "meteo") == {
        "123750000": "climate",
        "123760000": "precipitation",
        "250180460": None,
    }
    assert set(kinds(climate, "hydro").values()) == {None}


def put_recorded_synop(store, data):
    """
    Store recorded IMGW-PIB files of tests/fixtures/synop and build their series.

    The monthly synop file of January 2026 (349190600, 353140200) and the climate
    year 1965 (353140200).
    """
    recorded = Path(__file__).parents[1] / "fixtures" / "synop" / "archives"
    for archive in (
        archive_files("pl.imgw.meteo_synop_daily", years=[2026], months=[1])[0],
        archive_files("pl.imgw.meteo_climate_daily", years=[1965])[0],
    ):
        content = (recorded / archive.server_path).read_bytes()
        response = DownloadResult(
            content, archive.url, '"s1"', "Sat, 17 Oct 2026 12:00:00 GMT", len(content)
        )
        write_archive(store, archive=archive, response=response)
    for dataset in ("pl.imgw.meteo_climate_daily", "pl.imgw.meteo_synop_daily"):
        assert build_series(data, raw_root=store, dataset=dataset).status == "new"


def test_meteo_kind_of_a_station_in_the_synop_series_is_synop(store, data):
    put_recorded_synop(store, data)
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        report = build_catalog(data, raw_root=store)

    kinds = {
        code: feature["properties"]["meteo_kind"]
        for code, feature in features(report).items()
    }
    # A synoptic station's programme includes the climate one: synop wins.
    assert (kinds["353140200"], kinds["349190600"]) == ("synop", "synop")


# The series meteo_kind comes from, in its order of precedence.
METEO_KIND_SERIES = (
    "pl.imgw.meteo_synop_daily",
    "pl.imgw.meteo_climate_daily",
    "pl.imgw.meteo_precip_daily",
)


def test_meteo_series_missing_from_the_data_root_are_named_for_meteo_kind(store, data):
    def series_missing():
        notices = []
        build_catalog(data, raw_root=store, on_notice=notices.append)
        return [(n.level, n.message) for n in notices if n.code == "series_missing"]

    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        none = series_missing()
        put_meteo(store, data, "pl.imgw.meteo_precip_daily")
        partial = series_missing()
        put_recorded_synop(store, data)
        complete = series_missing()

    # Without any of them every meteorological station has a null kind: a warning.
    assert none == [
        (
            "warning",
            message(
                "catalog.meteo_kind_without_series",
                datasets=", ".join(METEO_KIND_SERIES),
                root=data.root,
                raw=store.root,
                dataset="pl.imgw.meteo_synop_daily",
            ),
        )
    ]
    # Without some, a station of a missing one has a lower kind or none.
    assert partial == [
        (
            "info",
            message(
                "catalog.meteo_kind_partial_series",
                sources=", ".join(METEO_KIND_SERIES),
                root=data.root,
                datasets="pl.imgw.meteo_synop_daily, pl.imgw.meteo_climate_daily",
                raw=store.root,
                dataset="pl.imgw.meteo_synop_daily",
            ),
        )
    ]
    assert complete == []


def test_location_precedence_rejections_and_reasons(
    store, data, tmp_path, isolated_reference_dir
):
    hydro_csv = HYDRO_CSV + cp1250(
        '"150000020","STACJA API","Rzeka (1)","00010"',
        '"150000021","STACJA STATYCZNA","Rzeka (1)","00015"',
    )
    hydro_api = [
        *RECORDINGS["hydro_current"]["json"],
        {
            "id_stacji": "150000020",
            "stacja": "STACJA API",
            "rzeka": "Rzeka",
            "lon": "18.3275",
            "lat": "49.9213",
        },
    ]
    static = isolated_reference_dir / "hydro_stations_locations.csv"
    static.write_text(
        "station_code,latitude,longitude\n"
        "150000020,50.0000,18.4000\n150000021,49.95453369,18.32665589\n",
        encoding="utf-8",
    )
    user = tmp_path / "moje.csv"
    user.write_text(
        "station_code,latitude,longitude,source\n"
        "149190311,50.0512,19.9512,GPS\n"  # API point is 0,0 -> user fills the gap
        "149190312,52,23,21,01,GPS\n"  # decimal commas: not the point 52, 23
        "150000021,50.1000,18.5000,ręczny\n"  # static location wins over user
        "150000020,50.1000,18.5000,ręczny\n",  # API wins over static and user
        encoding="utf-8",
    )
    notices = []
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router, hydro_csv=hydro_csv, hydro_api=hydro_api)
        report = build_catalog(
            data, raw_root=store, user_locations=user, on_notice=notices.append
        )
    found = features(report)

    def props(code):
        return found[code]["properties"]

    assert props("150000020")["location_source"] == "pl.imgw.hydro_now"
    assert found["150000020"]["geometry"]["coordinates"] == [18.3275, 49.9213]
    assert props("150000021")["location_source"] == "static"
    assert found["150000021"]["geometry"]["coordinates"] == [18.32665589, 49.95453369]
    assert props("149190311")["location_source"] == "user"
    assert props("149190311")["location_missing_reason"] is None
    assert found["149190311"]["geometry"]["coordinates"] == [19.9512, 50.0512]
    assert found["149190313"]["geometry"] is None
    assert props("149190313")["location_missing_reason"] == "outside_country"
    assert found["149190312"]["geometry"] is None
    assert props("149190312")["location_missing_reason"] == "none"
    assert any("149190311" in p and "zero" in p for p in report.problems)
    assert any("149190313" in p and "outside_country" in p for p in report.problems)
    assert any("149190312" in p and "more cells" in p for p in report.problems)
    codes = {notice.code for notice in notices}
    assert {
        "location_rejected",
        "location_source",
        "station_without_location",
        "license_terms",
    } <= codes
    assert any("GPS" in n.message and n.code == "location_source" for n in notices)
    sources = json.loads(
        report.version.with_name("stations.geojson.meta.json").read_text("utf-8")
    )["extra"]["catalog"]
    assert {s["source"] for s in sources} >= {"user", "static"}
    assert (
        next(s for s in sources if s["source"] == "user")["sha256"]
        == hashlib.sha256(user.read_bytes()).hexdigest()
    )
    static_source = next(s for s in sources if s["source"] == "static")
    assert static_source["available"] is True and static_source["count"] == 2
    assert static_source["sha256"] == hashlib.sha256(static.read_bytes()).hexdigest()


def test_missing_static_file_is_a_warning_that_counts_the_unlocated_map_stations(
    store, data, isolated_reference_dir
):
    static = isolated_reference_dir / "hydro_stations_locations.csv"

    def build():
        notices = []
        report = build_catalog(data, raw_root=store, on_notice=notices.append)
        static_notices = [
            n.message
            for n in notices
            if n.code == "source_missing" and n.level == "warning"
        ]
        problem_notices = [n for n in notices if n.code == "catalog_problem"]
        assert not any("reference_data" in n.message for n in problem_notices)
        return report, static_notices

    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        report, notices = build()
        sync_details(store, router)
        detailed, detailed_notices = build()
        # The file the warning asks for, with points of the two stations of the map
        # the current-data API does not locate (149190311 at 0,0, 149190312 none).
        static.write_text(
            "station_code,latitude,longitude\n"
            "149190311,50.0512,19.9512\n149190312,50.0612,19.9612\n",
            encoding="utf-8",
        )
        located, located_notices = build()

    path = static.as_posix()
    # Without the station details the cost of the missing file is unknown.
    unknown = message("catalog.static_missing", static_path=path)
    assert (report.status, notices) == ("new", [unknown])
    assert unknown in report.problems
    sources = json.loads(
        report.version.with_name("stations.geojson.meta.json").read_text("utf-8")
    )["extra"]["catalog"]
    static_source = next(s for s in sources if s["source"] == "static")
    assert static_source["available"] is False
    assert static_source["sha256"] is None and static_source["count"] == 0
    assert all(
        f["properties"]["location_source"] != "static"
        for f in features(report).values()
    )
    # With them, the stations of hydro.imgw.pl's map left without a location are
    # exactly those the file would locate: they are counted.
    counted = message(
        "catalog.static_missing_stations",
        static_path=path,
        count=2,
        example="149190311",
    )
    assert detailed_notices == [counted] and counted in detailed.problems
    assert located_notices == []
    assert not any("reference_data" in problem for problem in located.problems)
    found = features(located)
    assert {
        code: found[code]["properties"]["location_source"]
        for code in ("149190311", "149190312")
    } == dict.fromkeys(("149190311", "149190312"), "static")


BORDER_POINTS = {
    # code: (longitude, latitude as published, accepted as located in Poland). The border
    # of PRG with the Kaliningrad Oblast crosses 21.5° E at 54.3239° N (ADR-018).
    "150000001": ("14.5617", "52.3492", True),  # Słubice, on the Odra
    "150000002": ("21.5000", "54.3250", True),  # 120 m beyond it: within 50 + 150 m
    "150000003": ("18.6320", "49.7500", True),  # Cieszyn
    "150000004": ("21.5000", "54.3270", False),  # 340 m beyond it
    # 368 m beyond it, published to 0.01°: within 50 m and its uncertainty (557 m) ...
    "150000008": ("20.46", "54.39", True),
    "150000009": ("20.4600", "54.3900", False),  # ... but not to 0.0001° (150 m)
    "150000005": ("20.5000", "54.7000", False),  # Kaliningrad
    "150000006": ("24.0300", "49.8400", False),  # Lviv
    "150000007": ("52.3492", "14.5617", False),  # Słubice with lon/lat swapped
}


def test_border_points_are_checked_against_polygon(store, data, tmp_path):
    hydro_csv = cp1250(
        *(f'"{code}","PUNKT {code}","Rzeka (1)","1"' for code in BORDER_POINTS)
    )
    user = tmp_path / "granica.csv"
    user.write_text(
        "station_code,latitude,longitude,source\n"
        + "".join(
            f"{code},{lat},{lon},test\n"
            for code, (lon, lat, _) in BORDER_POINTS.items()
        ),
        encoding="utf-8",
    )
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router, hydro_csv=hydro_csv, hydro_api=[])
        report = build_catalog(data, raw_root=store, user_locations=user)
    found = features(report)
    for code, (_, _, inside) in BORDER_POINTS.items():
        assert (found[code]["geometry"] is not None) is inside, code
        expected = None if inside else "outside_country"
        assert found[code]["properties"]["location_missing_reason"] == expected, code


def test_border_check_needs_no_gis_packages():
    script = (
        "import sys\n"
        "for name in ('pyproj', 'shapefile', 'osgeo', 'shapely', 'pandas'): sys.modules[name] = None\n"
        "from obserwator.store.catalog import _evaluate\n"
        "assert _evaluate('14.5617', '52.3492')[0] == (14.5617, 52.3492)\n"
        "assert _evaluate('21.5000', '54.3270') == 'outside_country'\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ},
    )
    assert result.returncode == 0, result.stderr


def test_uncertainty_follows_published_decimals(store, data, tmp_path):
    hydro_csv = HYDRO_CSV + cp1250('"150000010","DWA MIEJSCA","Raba (213)","1"')
    user = tmp_path / "u.csv"
    user.write_text(
        "station_code,latitude,longitude,source\n"
        "149190312,50.0512,19.9512,a\n150000010,50.05,19.95,b\n",
        encoding="utf-8",
    )
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router, hydro_csv=hydro_csv)
        found = features(build_catalog(data, raw_root=store, user_locations=user))
    assert found["149190312"]["properties"]["location_uncertainty_m"] == 150.0
    assert found["150000010"]["properties"]["location_uncertainty_m"] == pytest.approx(
        556.6, abs=0.1
    )
    assert found["123750000"]["properties"]["location_uncertainty_m"] == pytest.approx(
        556.6, abs=0.1
    )  # API 52.23
    assert found["149190312"]["geometry"]["coordinates"] == [19.9512, 50.0512]


def test_hydrographic_code_text_prefix_and_river_order(store, data):
    hydro_csv = HYDRO_CSV + cp1250(
        '" 150150190","PODGÓRZYN","Podgórna (16288)","01284"',
        '" 150150200","SOSNÓWKA","Sośniak (16288832)","01286"',
    )
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router, hydro_csv=hydro_csv)
        found = features(build_catalog(data, raw_root=store))
    raba = found["149190310"]["properties"]
    assert raba["hydrographic_code"] == "213"
    assert raba["river_order"] == 12
    assert raba["river"] == "Raba"  # from the public API field "rzeka"
    tributary = found["150150200"]["properties"]
    assert (
        tributary["hydrographic_code"] == "16288832"
        and tributary["river_order"] == 1286
    )
    assert tributary["river"] == "Sośniak"  # historical station: river from the list
    assert sorted(
        code
        for code, f in found.items()
        if (f["properties"]["hydrographic_code"] or "").startswith("16288")
    ) == [
        "150150190",
        "150150200",
    ]


def test_geojson_is_rfc7946_and_sidecar_records_sources(
    store, data, isolated_reference_dir
):
    static = isolated_reference_dir / "hydro_stations_locations.csv"
    static.write_text(
        "station_code,latitude,longitude\n149190312,50.0512,19.9512\n", encoding="utf-8"
    )
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        report = build_catalog(data, raw_root=store)
    raw = report.version.read_bytes()
    document = json.loads(raw)
    assert report.version.relative_to(data.root).as_posix() == (
        f"stations/versions/imgw_stations/{datetime.now(UTC).date().isoformat()}_{hashlib.sha256(raw).hexdigest()[:8]}/stations.geojson"
    )
    assert document["type"] == "FeatureCollection"
    # no crs member, no catalog date; the lines of ADR-012 D4
    assert set(document) == {"type", "features", "attribution", "terms_notice"}
    for feature in document["features"]:
        assert (
            feature["type"] == "Feature"
            and feature["id"] == feature["properties"]["station_code"]
        )
        assert set(feature["properties"]) == PROPERTIES
        geometry = feature["geometry"]
        assert geometry is None or (
            geometry["type"] == "Point" and len(geometry["coordinates"]) == 2
        )
    warsaw = next(f for f in document["features"] if f["id"] == "123750000")
    assert warsaw["geometry"]["coordinates"] == [21.01, 52.23]  # [lon, lat]
    assert (
        warsaw["properties"]["kind"] == "meteo"
        and warsaw["properties"]["location_source"] == "pl.imgw.meteo_now"
    )
    # A location from the static file of the hydro.imgw.pl map adds H and RH.
    static_station = next(f for f in document["features"] if f["id"] == "149190312")
    assert static_station["properties"]["location_source"] == "static"
    lines = attribution("imgw", "gugik") | attribution("imgw_hydro")
    assert {key: document[key] for key in lines.fields()} == lines.fields()
    meta = json.loads(
        report.version.with_name("stations.geojson.meta.json").read_text(
            encoding="utf-8"
        )
    )
    assert (
        meta["schema"] == "obserwator-meta/1"
        and meta["sha256"] == hashlib.sha256(raw).hexdigest()
    )
    assert meta["size_bytes"] == len(raw)
    assert meta["license"]["id"] == "IMGW-PIB"
    assert meta["license"]["attribution"] == ". ".join(lines.attribution)
    assert meta["extra"]["version"]["label_source"] == "downloaded"
    by_source = {entry["source"]: entry for entry in meta["extra"]["catalog"]}
    assert set(by_source) == {
        "imgw_hydro_stations",
        "imgw_meteo_stations",
        "api_hydro",
        "api_meteo",
        "static",
        "hydro_details",
        "meteo_details",
    }
    assert (
        by_source["imgw_hydro_stations"]["sha256"]
        == hashlib.sha256(HYDRO_CSV).hexdigest()
    )
    assert by_source["imgw_hydro_stations"]["url"] == HYDRO_LIST.url
    assert by_source["imgw_hydro_stations"]["file"].startswith(
        "archives/versions/dane_hydrologiczne/lista_stacji_hydro/"
    )
    assert by_source["api_hydro"]["count"] == 4 and by_source["api_hydro"][
        "fetched_at"
    ].endswith("Z")
    assert all(
        len(entry["sha256"]) == 64
        for source, entry in by_source.items()
        if source not in ("hydro_details", "meteo_details")
    )
    assert by_source["static"] == {
        "source": "static",
        "url": None,
        "file": "hydro_stations_locations.csv",
        "fetched_at": None,
        "count": 1,
        "sha256": hashlib.sha256(static.read_bytes()).hexdigest(),
        "available": True,
    }
    # Without the station details of hydro.imgw.pl the source is recorded as absent.
    assert by_source["hydro_details"] == {
        "source": "hydro_details",
        "url": None,
        "file": None,
        "fetched_at": None,
        "count": 0,
        "sha256": None,
        "available": False,
    }


def details_of(feature):
    return {key: feature["properties"][key] for key in DETAILS_PROPERTIES}


def sidecar(report):
    return json.loads(
        report.version.with_name("stations.geojson.meta.json").read_text("utf-8")
    )


def test_station_details_of_hydro_imgw_pl_fill_the_hydro_stations_only(
    store, data, isolated_reference_dir
):
    notices, progress = [], []
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        without = build_catalog(
            data, raw_root=store, on_notice=notices.append, on_progress=progress.append
        )
        stored = sync_details(store, router)
        detailed_notices, detailed_progress = [], []
        report = build_catalog(
            data,
            raw_root=store,
            on_notice=detailed_notices.append,
            on_progress=detailed_progress.append,
        )
    before, found = features(without), features(report)
    nothing = dict.fromkeys(DETAILS_PROPERTIES)
    assert all(details_of(feature) == nothing for feature in before.values())
    # The details add no station (Warszawa-Bulwary is on no fixture list) and
    # change no other property.
    assert list(found) == list(before)
    for code, feature in found.items():
        assert feature["geometry"] == before[code]["geometry"], code
        assert {
            key: value
            for key, value in feature["properties"].items()
            if key not in DETAILS_PROPERTIES
        } == {
            key: value
            for key, value in before[code]["properties"].items()
            if key not in DETAILS_PROPERTIES
        }, code
    # Kłodzko's page.
    assert details_of(found["149190310"]) == {
        "established_year": 1884,
        "gauge_zero_m": 281.617,
        "gauge_zero_datum": "EVRF2007",
        "gauge_zero_vertical_crs": "EPSG:9651",
        "river_km": 130.04,
        "catchment_area_km2": 1082.27,
        "province": "dolnośląskie",
        "district": "kłodzki",
        "warning_level_cm": 160,
        "alarm_level_cm": 240,
        "absolute_min_level_cm": 28,
        "absolute_min_level_dates": "1950-08-31",
        "absolute_max_level_cm": 890,
        "absolute_max_level_dates": "1997-07-08",
        "details_source": "hydro_details",
    }
    # Świnoujście's page: a sea gauge has no catchment area (0 on the page).
    assert details_of(found["149190311"]) == {
        "established_year": 1810,
        "gauge_zero_m": -4.915,
        "gauge_zero_datum": "EVRF2007",
        "gauge_zero_vertical_crs": "EPSG:9651",
        "river_km": 0.0,
        "catchment_area_km2": None,
        "province": "zachodniopomorskie",
        "district": "Świnoujście",
        "warning_level_cm": 560,
        "alarm_level_cm": 580,
        "absolute_min_level_cm": 366,
        "absolute_min_level_dates": "18.10.1967",
        "absolute_max_level_cm": 696,
        "absolute_max_level_dates": "1874-02-10",
        "details_source": "hydro_details",
    }
    # A page without levels and with a gauge zero of 0: no levels, no gauge zero
    # and no datum; the dates as published, white space collapsed.
    assert details_of(found["149190312"]) == {
        "established_year": 2017,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "gauge_zero_vertical_crs": None,
        "river_km": 421.68,
        "catchment_area_km2": 84855.61,
        "province": "mazowieckie",
        "district": "Warszawa",
        "warning_level_cm": None,
        "alarm_level_cm": None,
        "absolute_min_level_cm": 104,
        "absolute_min_level_dates": "2025-09-02, 2025-09-03, 2025-09-04, 2025-09-05",
        "absolute_max_level_cm": 873,
        "absolute_max_level_dates": "1960-07-31",
        "details_source": "hydro_details",
    }
    # A hydro station without a page and every meteo station have no details.
    assert details_of(found["149190313"]) == nothing
    assert [
        code
        for code, feature in found.items()
        if feature["properties"]["kind"] == "meteo" and details_of(feature) != nothing
    ] == []
    assert {f["properties"]["kind"] for f in found.values()} == {"hydro", "meteo"}

    # The lines of hydro.imgw.pl (RH) only with details.
    plain = attribution("imgw", "gugik")
    lines = plain | attribution("imgw_hydro")
    assert lines != plain
    first = json.loads(without.version.read_bytes())
    second = json.loads(report.version.read_bytes())
    assert {key: first[key] for key in plain.fields()} == plain.fields()
    assert {key: second[key] for key in lines.fields()} == lines.fields()
    assert sidecar(without)["license"]["attribution"] == ". ".join(plain.attribution)
    assert sidecar(report)["license"]["attribution"] == ". ".join(lines.attribution)

    absent = next(
        e
        for e in sidecar(without)["extra"]["catalog"]
        if e["source"] == "hydro_details"
    )
    assert absent == {
        "source": "hydro_details",
        "url": None,
        "file": None,
        "fetched_at": None,
        "count": 0,
        "sha256": None,
        "available": False,
    }
    entry = next(
        e for e in sidecar(report)["extra"]["catalog"] if e["source"] == "hydro_details"
    )
    # Every stored page counts, also the one of no catalog station; the null is not stored.
    assert (entry["available"], entry["count"], entry["url"]) == (True, 4, DETAILS_URL)
    assert entry["file"] == stored.relative_to(store.root).as_posix()
    assert entry["file"].startswith("archives/versions/station/hydro/status/")
    assert entry["sha256"] == hashlib.sha256(stored.read_bytes()).hexdigest()
    assert entry["fetched_at"].endswith("Z")

    # The details' own notice; the absent static file has another (a warning).
    (missing,) = [
        n
        for n in notices
        if n.code == "source_missing" and DETAILS_DATASET in n.message
    ]
    assert missing.level == "info"
    assert "store sync" in missing.message
    assert f"--datasets {DETAILS_DATASET}" in missing.message
    assert not any(
        n.code == "source_missing" and DETAILS_DATASET in n.message
        for n in detailed_notices
    )
    # Seven steps: four sources, the station details (step 5 for each of the two
    # datasets, hydrological first), the assembly and the publication.
    for steps, details_status in ((progress, "missing"), (detailed_progress, "done")):
        assert [(p.current, p.total) for p in steps] == [
            (i, 7) for i in (1, 2, 3, 4, 5, 5, 6, 7)
        ]
        assert steps[4].status == details_status
        assert steps[5].status == "missing"


def test_check_catalog_follows_the_station_details(store, data, tmp_path):
    def check():
        progress = []
        plan = check_catalog(data, raw_root=store, on_progress=progress.append)
        # Four sources, the two details, then the location file, series and catalog.
        assert {p.total for p in progress} == {9}
        (step,) = [p for p in progress if p.current == 5]
        assert step.status == source_actions(plan)["hydro_details"]
        return source_actions(plan)["hydro_details"], plan.actions[-1].status

    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        build_catalog(data, raw_root=store)
        # Neither the raw root nor the catalog has details: nothing to pick up.
        assert check() == ("current", "current")
        sync_details(store, router)
        assert check() == ("newer", "newer")
        build_catalog(data, raw_root=store)
        assert check() == ("current", "current")
        # A page changed on the service: a new stored version is newer again.
        sync_details(store, router, details_answers(alarmValue=250.0))
        assert check() == ("newer", "newer")
    # Without a catalog the build is due.
    other = init_store(tmp_path / "other", kind="data")
    plan = check_catalog(other, raw_root=store)
    assert source_actions(plan)["hydro_details"] == "missing"


def test_a_slot_with_windows_separators_is_refused_and_its_posix_form_published(data):
    # A slot is a store path with "/" on every platform: str() of a relative Path on
    # Windows gives "\", refused before anything is written, as_posix() publishes.
    local = PureWindowsPath(catalog._CATALOG_DIRS["IMGW"])
    body = b'{"type":"FeatureCollection","features":[]}\n'
    sha = hashlib.sha256(body).hexdigest()

    def publish(slot):
        return catalog._publish_version(
            data.root,
            slot=slot,
            name=catalog.CATALOG_FILE,
            data=body,
            meta={"sha256": sha},
            label="2026-11-30",
        )

    before = tree(data.root)
    with pytest.raises(ObserwatorValidationError, match="unsafe archive path"):
        publish(str(local))
    assert tree(data.root) == before
    path, created = publish(local.as_posix())
    assert created
    assert path.relative_to(data.root).as_posix() == (
        f"stations/versions/imgw_stations/2026-11-30_{sha[:8]}/stations.geojson"
    )


METEO_RECORDINGS = {
    item["case"]: item
    for item in json.loads(
        (FIXTURES / "meteo_details_recordings.json").read_text(encoding="utf-8")
    )["interactions"]
}
METEO_DETAILS_DATASET = "pl.imgw.meteo_details"
METEO_DETAILS_URL = METEO_RECORDINGS["status_unknown"]["url"].split("?", 1)[0]


def meteo_answers():
    """
    Meteorological station pages of hydro.imgw.pl by the code of its map.

    The recorded page of Warszawa-Bielany is re-keyed to the fixture station
    123750000 (located by the current-data API), that of Hel to 123760000 (which
    the API does not locate); Śnieżka keeps its own code, which no fixture list
    holds, and 999999999 is the recorded null of a code the backend does not know.
    """

    def page(recorded, code):
        answer = copy.deepcopy(METEO_RECORDINGS[f"status_{recorded}"]["json"])
        answer["id"] = code
        return answer

    return {
        "123750000": page("252200150", "123750000"),
        "123760000": page("354180135", "123760000"),
        "350150510": METEO_RECORDINGS["status_350150510"]["json"],
        "999999999": METEO_RECORDINGS["status_unknown"]["json"],
    }


def sync_meteo_details(store, router, answers):
    """Put meteorological station details into the store as ``store sync`` does."""
    recorded = METEO_RECORDINGS["map"]
    template = recorded["json"]["stations"][0]
    stations = [{**template, "id": code} for code in answers]
    router.get(recorded["url"]).mock(
        return_value=httpx.Response(
            200, json={**recorded["json"], "stations": stations}
        )
    )
    for code, answer in answers.items():
        router.get(f"{METEO_DETAILS_URL}?id={code}").mock(
            return_value=httpx.Response(
                200,
                content=json.dumps(answer).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
        )
    report = sync_store(store, datasets=[METEO_DETAILS_DATASET])
    assert [item.status for item in report.items] == ["new"], report.items
    return report.items[0].version


def test_meteo_station_details_give_elevation_and_a_location_of_their_own(
    store, data, tmp_path
):
    notices = []
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        without = build_catalog(data, raw_root=store, on_notice=notices.append)
        stored = sync_meteo_details(store, router, meteo_answers())
        stale = check_catalog(data, raw_root=store)
        progress = []
        report = build_catalog(data, raw_root=store, on_progress=progress.append)
        plan = check_catalog(data, raw_root=store)
    before, found = features(without), features(report)
    # The details add no station (Śnieżka is on no fixture list).
    assert list(found) == list(before)
    warsaw, bez = found["123750000"]["properties"], found["123760000"]["properties"]
    # The API's point still comes first; the page gives the elevation.
    assert found["123750000"]["geometry"] == before["123750000"]["geometry"]
    assert (warsaw["location_source"], warsaw["elevation_m"]) == (
        "pl.imgw.meteo_now",
        98.0,
    )
    assert warsaw["details_source"] == "meteo_details"
    # A station the API does not locate gets the point of its page, with its source.
    assert before["123760000"]["geometry"] is None
    assert found["123760000"]["geometry"] == {
        "type": "Point",
        "coordinates": [18.811945, 54.60361],
    }
    assert {
        key: bez[key]
        for key in (
            "location_source",
            "location_uncertainty_m",
            "location_missing_reason",
            "elevation_m",
            "details_source",
        )
    } == {
        "location_source": "pl.imgw.meteo_details",
        "location_uncertainty_m": 150.0,
        "location_missing_reason": None,
        "elevation_m": 1.0,
        "details_source": "meteo_details",
    }
    # Nothing else changes: every other property, and every other station whole.
    changed = {"location_source", "location_uncertainty_m", "location_missing_reason"}
    changed |= {"elevation_m", "details_source"}
    for code in ("123750000", "123760000"):
        assert {
            k: v for k, v in found[code]["properties"].items() if k not in changed
        } == {k: v for k, v in before[code]["properties"].items() if k not in changed}
    assert {c: f for c, f in found.items() if c not in ("123750000", "123760000")} == {
        c: f for c, f in before.items() if c not in ("123750000", "123760000")
    }

    # The lines of hydro.imgw.pl (RH) with the details, in the catalog and in
    # the stations export.
    lines = attribution("imgw", "gugik") | attribution("imgw_hydro")
    document = json.loads(report.version.read_bytes())
    assert {key: document[key] for key in lines.fields()} == lines.fields()
    exported = json.loads("".join(export_stations(data, provider="IMGW", kind="meteo")))
    assert exported["attribution"] == document["attribution"]

    # The sidecar records the stored file; the build reads it in step 5, after the
    # hydrological details.
    entry = next(
        e for e in sidecar(report)["extra"]["catalog"] if e["source"] == "meteo_details"
    )
    assert (entry["available"], entry["count"], entry["url"]) == (
        True,
        3,
        METEO_DETAILS_URL,
    )
    assert entry["file"] == stored.relative_to(store.root).as_posix()
    assert entry["sha256"] == hashlib.sha256(stored.read_bytes()).hexdigest()
    assert (progress[5].current, progress[5].status) == (5, "done")
    # Before the sync the build named it in an info notice.
    (missing,) = [
        n
        for n in notices
        if n.code == "source_missing" and METEO_DETAILS_DATASET in n.message
    ]
    assert missing.level == "info"
    assert f"--datasets {METEO_DETAILS_DATASET}" in missing.message
    # check_catalog sees the new details, then the catalog built from them.
    assert source_actions(stale)["meteo_details"] == "newer"
    assert stale.actions[-1].status == "newer"
    assert source_actions(plan)["meteo_details"] == "current"
    assert plan.actions[-1].status == "current"


def test_meteo_details_of_no_catalog_station_leave_the_catalog_byte_identical(
    store, data
):
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        first = build_catalog(data, raw_root=store)
        content = first.version.read_bytes()
        answers = meteo_answers()
        sync_meteo_details(
            store, router, {code: answers[code] for code in ("350150510", "999999999")}
        )
        again = build_catalog(data, raw_root=store)
    assert again.status == "unchanged" and again.version == first.version
    assert again.version.read_bytes() == content


def test_identical_content_next_day_is_unchanged(store, data, tmp_path, monkeypatch):
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        first = build_catalog(data, raw_root=store)
        sidecar = first.version.with_name("stations.geojson.meta.json").read_bytes()

        class Tomorrow(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(days=1)

        monkeypatch.setattr(catalog, "datetime", Tomorrow)
        second = build_catalog(data, raw_root=store)
        assert second.status == "unchanged" and second.version == first.version
        assert (
            first.version.with_name("stations.geojson.meta.json").read_bytes()
            == sidecar
        )
        user = tmp_path / "u.csv"
        user.write_text(
            "station_code,latitude,longitude,source\n149190312,50.0512,19.9512,a\n",
            encoding="utf-8",
        )
        third = build_catalog(data, raw_root=store, user_locations=user)
    assert first.status == "new" and third.status == "new"
    assert third.version.parent.name.startswith(
        (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    )
    assert len(list((data.root / "stations/versions/imgw_stations").iterdir())) == 2


def test_check_catalog_is_offline_and_writes_nothing(store, data, tmp_path):
    notices = []
    before = tree(store.root), tree(data.root)
    with respx.mock(assert_all_mocked=True) as offline:  # any request fails the test
        plan = check_catalog(data, raw_root=store, on_notice=notices.append)
        assert not offline.calls
    assert plan.items == ()
    # The station details of hydro.imgw.pl are optional: without a catalog their
    # action is missing too, but no source_missing notice is given for them.
    assert source_actions(plan) == dict.fromkeys(
        (
            "imgw_hydro_stations",
            "imgw_meteo_stations",
            "api_hydro",
            "api_meteo",
            "hydro_details",
            "meteo_details",
        ),
        "missing",
    )
    assert plan.actions[-1].status == "missing"
    assert [n.code for n in notices] == ["source_missing"] * 4
    assert (tree(store.root), tree(data.root)) == before

    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
    # Stored sources without a catalog: the build is due.
    plan = check_catalog(data, raw_root=store)
    assert set(source_actions(plan).values()) == {"missing"}
    assert plan.actions[-1].status == "missing"
    build_catalog(data, raw_root=store)
    before = tree(store.root), tree(data.root)

    user = tmp_path / "u.csv"
    user.write_text(
        "station_code,latitude,longitude,source\n149190312,50.0512,19.9512,a\n",
        encoding="utf-8",
    )
    with respx.mock(assert_all_mocked=True) as offline:
        plan = check_catalog(data, raw_root=store)
        with_user = check_catalog(data, raw_root=store, user_locations=user)
        assert not offline.calls
    assert set(source_actions(plan).values()) == {"current"}
    assert plan.actions[-1].status == "current"
    assert set(source_actions(with_user).values()) == {"current"}
    assert any(a.status == "newer" and "user" in a.detail for a in with_user.actions)
    assert with_user.actions[-1].status == "newer"
    assert (tree(store.root), tree(data.root)) == before


SOURCE_DATASETS = {
    "imgw_hydro_stations": "pl.imgw.hydro_stations",
    "imgw_meteo_stations": "pl.imgw.meteo_stations",
    "api_hydro": "pl.imgw.hydro_now",
    "api_meteo": "pl.imgw.meteo_now",
}


def test_catalog_builds_and_checks_with_the_network_off(store, data):
    with respx.mock(assert_all_called=False) as router:
        mock_sources(router)
        synced = sync_store(store, datasets=IMGW_SOURCES)
    stored = {
        item.slot.split(":")[1]: item.version.relative_to(store.root).as_posix()
        for item in synced.items
    }
    with respx.mock(assert_all_mocked=True) as offline:  # no route: any request fails
        report = build_catalog(data, raw_root=store)
        plan = check_catalog(data, raw_root=store)
        assert not offline.calls
    assert report.status == "new" and report.station_count == 6
    assert set(source_actions(plan).values()) == {"current"}
    meta = json.loads(
        report.version.with_name("stations.geojson.meta.json").read_text("utf-8")
    )
    files = {
        entry["source"]: entry["file"]
        for entry in meta["extra"]["catalog"]
        if entry["source"] in SOURCE_DATASETS
    }
    assert files == {
        source: stored[dataset] for source, dataset in SOURCE_DATASETS.items()
    }
    assert files["api_hydro"].startswith("archives/versions/api/data/hydro/")
    # The stored API answer is station metadata: the kept fields only.
    stations = json.loads((store.root / files["api_hydro"]).read_bytes())
    assert {key for row in stations for key in row} <= {
        "id_stacji",
        "stacja",
        "rzeka",
        "lon",
        "lat",
    }


@pytest.mark.parametrize(
    "missing",
    [("pl.imgw.hydro_now",), ("pl.imgw.hydro_stations", "pl.imgw.meteo_now")],
    ids=["hydro_now", "list_and_meteo_now"],
)
def test_build_without_a_stored_source_names_it_and_writes_nothing(
    store, data, missing
):
    with respx.mock(assert_all_called=False) as router:
        mock_sources(router)
        sync_store(store, datasets=[key for key in IMGW_SOURCES if key not in missing])
    before = tree(store.root), tree(data.root)
    with respx.mock(assert_all_mocked=True) as offline:
        with pytest.raises(ObserwatorStoreError) as error:
            build_catalog(data, raw_root=store)
        assert not offline.calls
    assert error.value.code == "not_found"
    assert error.value.details == {
        "reason": "missing_source",
        "datasets": list(missing),
    }
    assert error.value.hint is not None
    assert "store sync" in error.value.hint and ",".join(missing) in error.value.hint
    assert (tree(store.root), tree(data.root)) == before


def test_check_catalog_tracks_static_file_presence(store, data, isolated_reference_dir):
    static = isolated_reference_dir / "hydro_stations_locations.csv"

    def static_action():
        (action,) = [
            a
            for a in check_catalog(data, raw_root=store).actions
            if "location file static" in a.detail
        ]
        return action

    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        build_catalog(data, raw_root=store)
        absent = static_action()
        assert absent.status == "current" and "missing file" in absent.detail
        static.write_text(
            "station_code,latitude,longitude\n149190312,50.0512,19.9512\n",
            encoding="utf-8",
        )
        assert static_action().status == "newer"
        assert build_catalog(data, raw_root=store).status == "new"
        assert static_action().status == "current"
        static.unlink()
        assert static_action().status == "newer"


def test_code_in_both_families_is_a_data_error(store, data):
    meteo_api = [
        *RECORDINGS["meteo_current"]["json"],
        {"kod_stacji": "149190310", "nazwa_stacji": "X", "lat": None, "lon": None},
    ]
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router, meteo_api=meteo_api)
        with pytest.raises(ObserwatorDataError, match="149190310"):
            build_catalog(data, raw_root=store)
    assert not (data.root / "stations").exists()


def test_code_listed_twice_is_reported_and_kept_once(store, data):
    meteo = METEO_CSV + cp1250(
        '"250199990","STACJA TESTOWA"," 4611"',
        '"250199990","STACJA TESTOWA","94660"',
    )
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router, meteo_csv=meteo)
        report = build_catalog(data, raw_root=store)
    assert report.status == "new"
    (problem,) = [p for p in report.problems if "250199990" in p]
    assert problem == (
        "List meteo: repeated station code 250199990 (STACJA TESTOWA, short code "
        "4611 and STACJA TESTOWA, short code 94660); the catalog uses the first row"
    )
    assert list(features(report)).count("250199990") == 1
    rows = [
        (row.station_code, row.short_code)
        for row in read_station_list(store, kind="meteo")
        if row.station_code == "250199990"
    ]
    assert rows == [("250199990", "4611"), ("250199990", "94660")]


def test_cancel_leaves_no_catalog_version(store, data):
    # Polled before the sources, after them and after the assembly: the last
    # poll before the version is published cancels the build.
    calls = iter([False, False, True])
    with respx.mock(assert_all_called=False) as router:
        sync_sources(store, router)
        report = build_catalog(data, raw_root=store, cancel=lambda: next(calls, True))
    assert report.status == "cancelled" and report.version is None
    assert not (data.root / "stations").exists()
    assert not any(data.root.glob(".incoming/*"))
    assert not any((store.root / ".incoming").iterdir())


def test_a_gauge_no_public_answer_places_stands_where_camels_pl_puts_it(
    store, data, tmp_path, monkeypatch
):
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    with respx.mock(assert_all_mocked=True) as router:
        mock_sources(router)
        sync_sources(store, router)
    before = features(build_catalog(data, raw_root=store))
    closed = next(
        code
        for code, item in before.items()
        if item["geometry"] is None and item["properties"]["kind"] == "hydro"
    )
    placed = next(
        code
        for code, item in before.items()
        if item["properties"]["location_source"] == "pl.imgw.hydro_now"
    )
    path = tmp_path / "camels.zip"
    release = build_camels_archive(
        path,
        version="2.2.0",
        gauges=(closed, placed),
        locations={closed: (50.25, 19.5), placed: (50.75, 18.5)},
    )

    with camels_releases(release):
        stored_release(store, path, release)
        planned = source_actions(check_catalog(data, raw_root=store))
        report = build_catalog(data, raw_root=store)
        found = features(report)
        lines = {
            code: read_station(data, station=code)["attribution"]
            for code in (closed, placed)
        }
        listed = run_command(
            "stations find",
            options={"source": "store", "root": data.root, "kind": "hydro"},
        )
        snapshot = read_snapshot(data.root)  # without a catalog of CAMELS-PL
        config.write_text(
            '[obserwator.instance.providers]\nCAMELS = "off"\n', encoding="utf-8"
        )
        without = features(build_catalog(data, raw_root=store))

    assert planned["pl.camels.release"] == "newer"
    assert found[closed]["geometry"]["coordinates"] == [19.5, 50.25]
    assert found[closed]["properties"]["location_source"] == "pl.camels.release"
    # IMGW-PIB's own point stays, whatever CAMELS-PL says.
    assert found[placed] == before[placed]
    citation = "https://doi.org/10.5281/zenodo.24725254"
    assert any(citation in line for line in lines[closed])
    assert not any("CAMELS" in line for line in lines[placed])
    assert any(citation in line for line in listed.attribution)
    assert not any("<doi>" in line for line in (*listed.attribution, *lines[closed]))
    # A page composes the line of such a station from the origins of the server's document.
    shown = shown_lines(snapshot, None)
    origin = shown["origins"]["camels_pl"]["attribution"]
    (cited,) = [line for line in origin if citation in line]
    assert cited in shown["order"]
    assert cited in {line["text"] for line in shown["screen_lines"]}
    assert not any("<doi>" in line for line in shown["order"])
    (record,) = [
        item
        for item in sidecar(report)["extra"]["catalog"]
        if item["source"] == "pl.camels.release"
    ]
    assert (record["release"], record["count"], record["located"]) == ("2.2.0", 2, 1)
    assert citation in sidecar(report)["license"]["attribution"]
    assert without[closed] == before[closed]
