"""
Copernicus Marine's sea platforms in the GUI's private API (ADR-047).

On the data root `sea_root` (the fixture root with CMEMS's catalog, the tide gauge
`DROGDEN`'s hourly series of 2019-12 and 2026-11 and the mooring `METER`'s profiles of
November 2026, `tests.unit.gui.sea`), served by an instance with ``CMEMS = "visible"``;
without an instance Copernicus Marine is off by default and nothing of it is served.
"""

from __future__ import annotations

import json
import re

import pytest

from obserwator.instance import parse_instance
from tests.unit.gui.conftest import HYDRO, METEO
from tests.unit.gui.sea import DROGDEN, METER, MOORINGS, NO_DATA, TIDE_GAUGE

ADCPS = "xx.cmems.adcp_profiles"
SAME_SITE = {"Sec-Fetch-Site": "same-origin", "Content-Type": "application/json"}
# The mooring's profiles on 2026-11-02 from 03:00 to 09:00 UTC (tests/unit/test_profiles.py)
METER_VARIABLES = {
    "T": {
        "unit": "degC",
        "depths": [1.0, 2.0, 5.0, 11.0],
        "first": "2026-11-02T03:00:00Z",
        "last": "2026-11-02T09:00:00Z",
        "values": 28,
    },
    "salinity": {
        "unit": "PSU",
        "depths": [1.0, 5.0, 11.0],
        "first": "2026-11-02T03:00:00Z",
        "last": "2026-11-02T09:00:00Z",
        "values": 21,
    },
    "current_speed": {
        "unit": "m/s",
        "depths": [2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3],
        "first": "2026-11-02T03:00:00Z",
        "last": "2026-11-02T09:00:00Z",
        "values": 56,
    },
    "current_direction": {
        "unit": "deg",
        "depths": [2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3],
        "first": "2026-11-02T03:00:00Z",
        "last": "2026-11-02T09:00:00Z",
        "values": 46,
    },
}
MONTH_VERSION = re.compile(
    r"(?P<month>[0-9]{4}-[0-9]{2})/[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9a-f]{8}"
)


@pytest.fixture
def client(make_client, sea_root, tmp_path):
    """A client of the private GUI on the sea root, Copernicus Marine served."""
    instance = parse_instance({"providers": {"CMEMS": "visible"}}, base=tmp_path)
    return make_client(sea_root, instance=instance)


def problem(answer, status, code):
    assert answer.status_code == status, answer.text
    assert answer.json()["code"] == code


def test_the_station_layer_names_each_platforms_type_and_profiles(client):
    stations = client.get("/api/stations").json()["stations"]
    by_code = {station["code"]: station for station in stations}

    sea = [station for station in stations if station["provider"] == "CMEMS"]
    assert len(sea) == 8
    assert {station["kind"] for station in sea} == {"sea"}
    gauge, meter, river = by_code[DROGDEN], by_code[METER], by_code[NO_DATA]
    assert (gauge["platform_types"], meter["platform_types"]) == ("TG", "MO")
    assert river["platform_types"] == "RF"
    # A series alone: its datasets and no profiles; its record from the history record
    assert gauge["datasets"] == [TIDE_GAUGE] and "profiles" not in gauge
    assert (gauge["first"], gauge["last"]) == ("2019", "2026")
    # Profiles alone: the record spans them
    assert (meter["datasets"], meter["profiles"]) == ([], [MOORINGS])
    assert (meter["first"], meter["last"]) == ("2026", "2026")
    # Neither: catalog only
    assert river["datasets"] == [] and "profiles" not in river
    assert (river["first"], river["last"]) == (None, None)
    # What a platform is belongs to sea platforms only
    others = [station for station in stations if station["kind"] != "sea"]
    assert {station["kind"] for station in others} == {"hydro", "meteo"}
    assert [
        station["code"]
        for station in others
        if "platform_types" in station or "profiles" in station
    ] == []


def test_a_platform_names_its_profiles_and_another_station_none(client):
    session = client.get("/api/session").json()
    meter = client.get(f"/api/stations/{METER}").json()
    gauge = client.get(f"/api/stations/{DROGDEN}").json()

    held = session["root"]["profiles"][MOORINGS]
    assert meter["profiles"] == [
        {
            "dataset": MOORINGS,
            "provider": "CMEMS",
            "time_unit": "profile",
            "version": held["version"],
            "sha256": held["sha256"],
            "downloaded_at": held["downloaded_at"],
            "variables": METER_VARIABLES,
        }
    ]
    assert MONTH_VERSION.fullmatch(held["version"])["month"] == "2026-11"
    assert meter["properties"]["platform"]["types"] == "MO"
    assert (meter["datasets"], meter["first"], meter["last"]) == ([], "2026", "2026")
    # A tide gauge holds a series, no profiles
    assert gauge["profiles"] == []
    assert [entry["dataset"] for entry in gauge["datasets"]] == [TIDE_GAUGE]
    assert (gauge["first"], gauge["last"]) == ("2019", "2026")
    for code in (HYDRO, METEO, NO_DATA):
        assert client.get(f"/api/stations/{code}").json()["profiles"] == []


def test_the_session_lists_copernicus_marine_its_series_and_profiles(client):
    session = client.get("/api/session").json()

    assert "CMEMS" in session["providers"]
    profiles = session["root"]["profiles"]
    assert list(profiles) == [MOORINGS]
    assert profiles[MOORINGS]["stations"] == 1
    assert set(profiles[MOORINGS]) == {"version", "sha256", "downloaded_at", "stations"}
    datasets = session["datasets"]
    assert (datasets[TIDE_GAUGE]["provider"], datasets[TIDE_GAUGE]["step"]) == (
        "CMEMS",
        "hour",
    )
    # Both profile datasets beside the series, unverified, whether the root holds them
    for key in (MOORINGS, ADCPS):
        assert datasets[key]["provider"] == "CMEMS"
        assert (datasets[key]["step"], datasets[key]["unverified"]) == (
            "profile",
            True,
        )
    assert TIDE_GAUGE in session["root"]["series"]


def test_profiles_are_never_served_as_a_series_or_a_file(client):
    problem(client.get(f"/api/series/{MOORINGS}/{METER}"), 404, "not_found")
    problem(client.get(f"/api/files/series/{MOORINGS}/{METER}"), 404, "not_found")
    table = {
        "table": "profiles",
        "datasets": [MOORINGS],
        "columns": ["depth"],
        "rows": [[1.0]],
    }
    problem(
        client.post(f"/api/files/table/{METER}", json=table, headers=SAME_SITE),
        404,
        "not_found",
    )
    # „Pobierz”: the series files only
    assert client.get(f"/api/downloads/{METER}").json()["series"] == []
    gauge = client.get(f"/api/downloads/{DROGDEN}").json()["series"]
    assert [entry["dataset"] for entry in gauge] == [TIDE_GAUGE]


def test_an_hourly_series_read_from_a_start_holds_only_its_months(client):
    path = f"/api/series/{TIDE_GAUGE}/{DROGDEN}"

    whole = client.get(path).json()
    recent = client.get(path, params={"start": "2026-11-02"}).json()

    assert whole["time_unit"] == "hour"
    assert [MONTH_VERSION.fullmatch(v)["month"] for v in whole["versions"]] == [
        "2019-12",
        "2026-11",
    ]
    assert whole["dates"][0] == "2019-12-30T00:00:00Z"
    # Only the months from the start are read, and only the hours from it kept
    assert [MONTH_VERSION.fullmatch(v)["month"] for v in recent["versions"]] == [
        "2026-11"
    ]
    assert recent["dates"][0] == "2026-11-02T00:00:00Z"
    assert recent["dates"] == [d for d in whole["dates"] if d >= "2026-11-02"]
    assert (
        recent["values"]["sea_level"]
        == whole["values"]["sea_level"][len(whole["dates"]) - len(recent["dates"]) :]
    )


def test_the_stations_file_holds_the_platforms(client):
    answer = client.get(
        "/api/files/stations", params={"provider": "CMEMS", "kind": "sea"}
    )

    assert answer.status_code == 200, answer.text
    features = json.loads(answer.content)["features"]
    codes = {feature["properties"]["station_code"] for feature in features}
    assert {DROGDEN, METER, NO_DATA} <= codes and len(codes) == 8


def test_without_copernicus_marine_served_nothing_of_the_sea_is_shown(
    make_client, sea_root
):
    client = make_client(sea_root)

    stations = client.get("/api/stations").json()["stations"]
    session = client.get("/api/session").json()

    assert {station["kind"] for station in stations} == {"hydro", "meteo"}
    assert [station for station in stations if "profiles" in station] == []
    assert "CMEMS" not in session["providers"]
    assert session["root"]["profiles"] == {}
    assert [key for key in session["datasets"] if key.startswith("xx.cmems.")] == []
    problem(client.get(f"/api/stations/{METER}"), 404, "not_found")
    problem(client.get(f"/api/series/{TIDE_GAUGE}/{DROGDEN}"), 404, "not_found")
