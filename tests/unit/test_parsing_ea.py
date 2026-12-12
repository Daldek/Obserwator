"""
EA's parsers (`obserwator._parsing.ea`, ADR-053) on answers recorded on 2026-12-12.

``hydrology-stations.json``: seven stations cut from the Hydrology API's list of 9,543
(its ``meta`` as answered): Felsted (flow and level, NRFA 37020, flood-monitoring
E22862), Cosford (a rain gauge, notation with a suffix), Mytholmroyd (flow, closed on
2018-06-25), Loudsmill (flow and level, a suffixed notation of co-located points),
Stourpaine Havelins (level, opened on 2025-06-24), Burton Coggles (a borehole) and
Badsey Brook (a water-quality sonde). ``flood-stations.json``: eight stations of the
flood-monitoring API's list of 5,561: Felsted, Knaresborough (two gauges, every field a
list), a rain gauge, Lowestoft (a tide gauge), two boreholes, a station whose notation
holds a dot and one without measures. ``readings-*``: Felsted's daily mean flow of 2025
(365 readings), its first months of 1970 (cut from the record before 2025) and its
15-minute level of 2025-01-01 (cut from the year). ``archive-2026-12-10.csv``: the
first 39 readings of the day's archive file, then one whose value is two values joined
by ``|``.
"""

import gzip
import json
import re
from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing import ea
from obserwator._parsing.ea import (
    DAILY_HYDRO,
    STATION_LIMIT,
    archive_url,
    packed,
    plain,
    read_archive_day,
    read_readings,
    read_stations,
    readings_url,
    station_code,
)
from obserwator.datasets import STATION_CODE_PATTERN, get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_ea_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "ea"
FELSTED = "bf679fd0-8d8f-4815-a569-ec798d81f324"
FLOW = f"{FELSTED}-flow-m-86400-m3s-qualified"
LEVEL = f"{FELSTED}-level-i-900-m-qualified"


def fixture(name):
    """A recorded answer as it came (a ``.gz`` fixture unpacked)."""
    data = (FIXTURES / name).read_bytes()
    return gzip.decompress(data) if name.endswith(".gz") else data


def test_a_code_names_the_service_and_fits_the_grammars():
    pattern = re.compile(get_provider("EA").station_code_pattern)
    union = re.compile(STATION_CODE_PATTERN)

    codes = [
        station_code("hydrology", FELSTED),
        station_code("hydrology", "6c6c174e-519f-4b02-9e3e-1737f2139417_445510"),
        station_code("hydrology", "71d40ef2-a19b-4bc5-99f7-28f3ddd0a637_2420_w2TH"),
        station_code("flood", "E22862"),
        station_code("flood", "_L32014_NE"),
    ]

    assert codes == [
        "EA-Hbf679fd08d8f4815",
        "EA-H6c6c174e519f4b02_445510",
        "EA-H71d40ef2a19b4bc5_2420_w2TH",
        "EA-FE22862",
        "EA-F_L32014_NE",
    ]
    assert all(pattern.fullmatch(code) and union.fullmatch(code) for code in codes)
    # A sonde's short id, a dot, nothing, a reference beyond 31 characters.
    assert [
        station_code("hydrology", "E03234A"),
        station_code("flood", "H_obs.upstream"),
        station_code("flood", ""),
        station_code("flood", "575092" + "_" * 40),
    ] == [None, None, None, None]


def test_the_hydrology_list_keeps_the_stations_of_kept_measures():
    stations, skipped = read_stations(
        fixture("hydrology-stations.json"), filename="stations.json"
    )

    named = {station.name: station for station in stations}
    # The borehole and the sonde have no kept measure.
    assert sorted(named) == [
        "Cosford",
        "Felsted",
        "Loudsmill",
        "Mytholmroyd",
        "Stourpaine Havelins",
    ]
    assert skipped == ()
    assert [station.code for station in stations] == sorted(
        station.code for station in stations
    )
    felsted = named["Felsted"]
    assert felsted.code == "EA-Hbf679fd08d8f4815"
    assert (felsted.kind, felsted.meteo_kind, felsted.active) == ("hydro", None, True)
    assert felsted.measures == (*DAILY_HYDRO, *ea.QUARTER_HYDRO)
    assert (felsted.first, felsted.last) == (date(1970, 5, 1), None)
    assert (felsted.river, felsted.catchment_km2) == ("River Chelmer", 132.1)
    assert felsted.facts["flood_station"] == "EA-FE22862"
    assert felsted.facts["nrfa_station_id"] == "37020"
    cosford = named["Cosford"]
    assert (cosford.kind, cosford.meteo_kind) == ("meteo", "precipitation")
    assert cosford.measures == (*ea.DAILY_RAIN, *ea.QUARTER_RAIN)
    closed = named["Mytholmroyd"]
    assert (closed.active, closed.last) == (False, date(2018, 6, 25))


def test_the_flood_list_gives_each_station_a_kind_and_leaves_out_bad_notations():
    stations, skipped = read_stations(
        fixture("flood-stations.json"), filename="stations.json"
    )

    kinds = {station.code: station.kind for station in stations}
    assert kinds == {
        "EA-F067027_TG_127": "hydro",
        "EA-FE21326": "meteo",
        "EA-FE22862": "hydro",
        "EA-FE70039": "sea",
        "EA-FE9030": "groundwater",
        "EA-FL2105": "hydro",
        "EA-FSJ28_34": "groundwater",
    }
    assert skipped == ("H_obs.upstream",)
    two = next(station for station in stations if station.code == "EA-FL2105")
    # Two gauges: the first name and position, active while one of them is.
    assert (two.name, two.latitude, two.longitude) == (
        "Knaresborough",
        54.008443,
        -1.47066,
    )
    assert (two.active, two.first) == (True, date(2000, 8, 14))
    rain = next(station for station in stations if station.code == "EA-FE21326")
    assert rain.meteo_kind == "precipitation"


def test_a_list_as_long_as_its_limit_is_cut_and_one_of_no_service_refused():
    document = json.loads(fixture("hydrology-stations.json"))
    document["meta"]["limit"] = len(document["items"])
    cut = json.dumps(document).encode()
    document["meta"] = {"publisher": "Environment Agency"}
    unnamed = json.dumps(document).encode()

    with pytest.raises(ObserwatorDataError, match=str(len(document["items"]))):
        read_stations(cut, filename="cut.json")
    with pytest.raises(ObserwatorDataError, match="neither"):
        read_stations(unnamed, filename="unnamed.json")
    assert ea.hydrology_stations_url().endswith(f"_limit={STATION_LIMIT}")


def test_a_stored_list_reads_as_the_answer_and_the_public_parser_gives_entries():
    answer = fixture("flood-stations.json")

    stored = packed(answer)
    entries = parse_ea_stations(stored, filename="stations.json.gz")

    assert packed(answer) == stored and plain(stored) == answer
    assert {entry.provider for entry in entries} == {"EA"}
    assert [entry.station_code for entry in entries][:2] == [
        "EA-F067027_TG_127",
        "EA-FE21326",
    ]


def test_a_period_of_readings_is_checked_by_its_series_and_days():
    year = fixture("readings-felsted-flow-m-2025.csv.gz")
    history = fixture("readings-felsted-flow-m-1970.csv")
    quarter = fixture("readings-felsted-level-i-2025-01-01.csv")

    assert (
        read_readings(
            year,
            measure=FLOW,
            start=date(2025, 1, 1),
            end=date(2026, 1, 1),
            filename="2025",
        )
        == 365
    )
    assert (
        read_readings(
            history, measure=FLOW, start=None, end=date(2025, 1, 1), filename="h"
        )
        == 245
    )
    assert (
        read_readings(
            quarter,
            measure=LEVEL,
            start=date(2025, 1, 1),
            end=date(2026, 1, 1),
            filename="q",
        )
        == 96
    )
    # Another series, a day outside the period.
    with pytest.raises(ObserwatorDataError, match="not of"):
        read_readings(
            year,
            measure=LEVEL,
            start=date(2025, 1, 1),
            end=date(2026, 1, 1),
            filename="x",
        )
    with pytest.raises(ObserwatorDataError, match="outside"):
        read_readings(
            year,
            measure=FLOW,
            start=date(2025, 1, 1),
            end=date(2025, 7, 1),
            filename="x",
        )
    assert readings_url(FLOW, None, date(2025, 1, 1)) == (
        "https://environment.data.gov.uk/hydrology/id/measures/"
        f"{FLOW}/readings.csv?max-date=2025-01-01&_limit=100000"
    )


def test_readings_as_many_as_asked_are_cut_and_a_csv_without_a_column_refused(
    monkeypatch,
):
    year = fixture("readings-felsted-flow-m-2025.csv.gz")
    monkeypatch.setattr(ea, "READINGS_LIMIT", 365)
    asked = {"measure": FLOW, "start": date(2025, 1, 1), "end": date(2026, 1, 1)}

    with pytest.raises(ObserwatorDataError, match="may be cut"):
        read_readings(year, filename="cut", **asked)
    with pytest.raises(ObserwatorDataError, match="quality"):
        read_readings(year.replace(b'"quality"', b'"q"', 1), filename="x", **asked)


def test_an_archive_day_is_checked_line_by_line_and_a_cut_file_refused():
    day = fixture("archive-2026-12-10.csv")

    assert read_archive_day(day, day=date(2026, 12, 10), filename="day") == 40
    assert read_archive_day(packed(day), day=date(2026, 12, 10), filename="day") == 40
    with pytest.raises(ObserwatorDataError, match="line break"):
        read_archive_day(day[:-2], day=date(2026, 12, 10), filename="cut")
    with pytest.raises(ObserwatorDataError, match="not of 2026-12-11"):
        read_archive_day(day, day=date(2026, 12, 11), filename="other")
    with pytest.raises(ObserwatorDataError, match="header"):
        read_archive_day(
            b"time,measure,value\r\n", day=date(2026, 12, 10), filename="h"
        )
    assert archive_url(date(2026, 12, 10)) == (
        "https://environment.data.gov.uk/flood-monitoring/archive/"
        "readings-2026-12-10.csv"
    )
