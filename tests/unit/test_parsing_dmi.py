"""
DMI's parsers (`obserwator._parsing.dmi`, ADR-050) on answers recorded on 2026-12-12.

``metobs-stations.json``: the 15 versions of five stations cut from ``metObs``' station
collection (1,544 versions of 449 stations): Pituffik (Greenland, three versions),
H. C. Andersen Airport (a rain gauge moved in 2025), Esbjerg Lufthavn and Københavns
Lufthavn (synoptic stations of other operators, four versions each) and
Landbohøjskolen (manual snow from 1860, closed in 1997, its current version without
type or owner). ``oceanobs-stations.json``: four tide gauges of ``oceanObs`` (233
versions of 178 stations): Københavns Havn (five versions), Skagen Havn (closed in
2021), Esbjerg Havn (from 1889) and a gauge of a seven-digit id. ``obs-*`` and
``ocean-*``: a station's year of one parameter (Landbohøjskolen's snow depth of 1996,
366 days; of 1960, none; Skagen Havn's sea level of 2021, 800 values to its closing).
``refused-parameter.json``: DMI's refusal of a parameter ``oceanObs`` lacks.
"""

import gzip
import json
import re
from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing.dmi import (
    LIMIT,
    observations_url,
    packed,
    plain,
    read_observations,
    read_refusal,
    read_stations,
    station_code,
    station_of,
    stations_url,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_dmi_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "dmi"


def fixture(name):
    """A recorded answer as it came (a ``.gz`` fixture unpacked)."""
    data = (FIXTURES / name).read_bytes()
    return gzip.decompress(data) if name.endswith(".gz") else data


def test_a_code_names_the_service_and_keeps_the_leading_zeros():
    pattern = re.compile(get_provider("DMI").station_code_pattern)

    assert station_code("metObs", "06180") == "DMI-M06180"
    assert station_code("oceanObs", "9004201") == "DMI-S9004201"
    assert station_of("DMI-M06180") == ("metObs", "06180")
    assert station_of("DMI-S30336") == ("oceanObs", "30336")
    assert all(pattern.fullmatch(code) for code in ("DMI-M06180", "DMI-S9004201"))
    assert [station_of(code) for code in ("DMI-6180", "DMI-X06180", "FMI-1")] == [
        None,
        None,
        None,
    ]


def test_a_station_is_its_current_version_with_the_parameters_of_all_versions():
    stations = {
        item.station_id: item
        for item in read_stations(
            fixture("metobs-stations.json"), filename="stations.json"
        )
    }

    assert list(stations) == ["04202", "05408", "06080", "06180", "30380"]
    moved = stations["05408"]
    # Its current version (valid from 2025-10-30) moved the gauge by about 900 m.
    assert (moved.latitude, moved.longitude) == (55.4709, 10.3188)
    assert (moved.owner, moved.type, moved.running) == ("DMI", "Pluvio", True)
    kastrup = stations["06180"]
    assert (kastrup.first, kastrup.last, kastrup.wmo) == (
        date(1983, 6, 16),
        None,
        "06180",
    )
    assert {"temp_dry", "precip_past1h", "pressure_at_sea"} <= set(kastrup.parameters)
    closed = stations["30380"]
    assert (closed.status, closed.last, closed.running) == (
        "Inactive",
        date(1997, 7, 2),
        False,
    )
    # DMI leaves the type and the owner of the old snow station empty.
    assert (closed.type, closed.owner, closed.first) == (None, None, date(1860, 1, 1))
    assert closed.parameters == ("snow_cover_man", "snow_depth_man")


def test_the_lists_give_meteorological_and_sea_stations():
    meteo = parse_dmi_stations(fixture("metobs-stations.json"))
    sea = parse_dmi_stations(fixture("oceanobs-stations.json"))

    assert [entry.station_code for entry in meteo][:2] == ["DMI-M04202", "DMI-M05408"]
    assert {(entry.kind, entry.provider) for entry in meteo} == {("meteo", "DMI")}
    assert [entry.station_code for entry in sea] == [
        "DMI-S20002",
        "DMI-S25148",
        "DMI-S30336",
        "DMI-S9004201",
    ]
    assert {entry.kind for entry in sea} == {"sea"}
    skagen = read_stations(fixture("oceanobs-stations.json"), filename="s")[0]
    assert (skagen.name, skagen.last, skagen.running) == (
        "Skagen Havn",
        date(2021, 1, 6),
        False,
    )


def test_a_stored_list_reads_as_the_answer():
    answer = fixture("oceanobs-stations.json")

    assert read_stations(packed(answer), filename="s") == read_stations(
        answer, filename="s"
    )
    assert plain(packed(answer)) == answer
    assert packed(answer) == packed(answer)


@pytest.mark.parametrize(
    "content",
    [
        b"<html/>",
        b'{"type": "Feature"}',
        # No self link names the service.
        b'{"type": "FeatureCollection", "features": [], "links": []}',
    ],
)
def test_bytes_of_no_station_collection_are_refused(content):
    with pytest.raises(ObserwatorDataError) as error:
        read_stations(content, filename="stations.json")

    assert "stations.json" in str(error.value)


def test_a_list_without_stations_is_refused():
    document = json.loads(fixture("metobs-stations.json"))
    document["features"] = []

    with pytest.raises(ObserwatorDataError):
        read_stations(json.dumps(document).encode(), filename="stations.json")


def test_a_year_counts_its_observations_an_empty_one_none():
    snow = fixture("obs-30380-1996-snow_depth_man.json.gz")
    sea = fixture("ocean-20002-2021-sealev_dvr.json.gz")
    empty = fixture("obs-30380-1960-snow_depth_man.json")

    assert (
        read_observations(
            snow,
            station_id="30380",
            parameter="snow_depth_man",
            year=1996,
            filename="f",
        )
        == 366
    )
    assert (
        read_observations(
            packed(sea),
            station_id="20002",
            parameter="sealev_dvr",
            year=2021,
            filename="f",
        )
        == 800
    )
    assert (
        read_observations(
            empty,
            station_id="30380",
            parameter="snow_depth_man",
            year=1960,
            filename="f",
        )
        == 0
    )


@pytest.mark.parametrize(
    ("station", "parameter", "year"),
    [
        ("30381", "snow_depth_man", 1996),
        ("30380", "temp_dry", 1996),
        ("30380", "snow_depth_man", 1997),
    ],
)
def test_an_answer_of_another_station_parameter_or_year_is_refused(
    station, parameter, year
):
    with pytest.raises(ObserwatorDataError):
        read_observations(
            fixture("obs-30380-1996-snow_depth_man.json.gz"),
            station_id=station,
            parameter=parameter,
            year=year,
            filename="f",
        )


def test_an_answer_as_long_as_the_limit_may_be_cut_and_is_refused():
    document = json.loads(fixture("obs-30380-1996-snow_depth_man.json.gz"))
    document["features"] = document["features"][:1] * LIMIT

    with pytest.raises(ObserwatorDataError) as error:
        read_observations(
            json.dumps(document).encode(),
            station_id="30380",
            parameter="snow_depth_man",
            year=1996,
            filename="f",
        )

    assert str(LIMIT) in str(error.value)


def test_a_year_asks_its_instants_and_the_lists_every_version():
    url = observations_url("oceanObs", "20002", "sealev_dvr", 2021)

    assert url == (
        "https://opendataapi.dmi.dk/v2/oceanObs/collections/observation/items?"
        "stationId=20002&parameterId=sealev_dvr"
        "&datetime=2021-01-01T00:00:00Z/2021-12-31T23:59:59Z&limit=300000"
    )
    assert stations_url("metObs") == (
        "https://opendataapi.dmi.dk/v2/metObs/collections/station/items?limit=10000"
    )


def test_a_refusal_gives_dmis_message():
    assert read_refusal(fixture("refused-parameter.json")) == (
        "parameter value should be one of: sealev_ln, tw, sea_reg, sealev_dvr"
    )
    assert read_refusal(b"<html/>") is None
