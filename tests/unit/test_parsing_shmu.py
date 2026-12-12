"""
SHMÚ's parsers (`obserwator._parsing.shmu`, ADR-050) on answers recorded on 2026-12-12.

``climate-stations.json``: four of the 102 stations of the answer of SHMÚ's ArcGIS layer
of climatological stations (ordered by ``meteo_id``): Holíč (``KSA``), Sliač and
Košice, letisko (``KSA, KSK``) and Tatranská Javorina (``KSA, DP``, 1,017 m).
``kli-inter-2026-09.json``: the rows of Holíč and Tatranská Javorina cut from the file
of September 2026 (3,060 rows of 102 stations), its ``statistics`` set to the rows
kept. ``listing-2026-09.html``: the listing of that month's folder.
"""

import json
import re
from pathlib import Path

import pytest

from obserwator._parsing.shmu import (
    STATION_LIMIT,
    month_url,
    read_month,
    read_stations,
    station_code,
    station_of,
    stations_url,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_shmu_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "shmu"


def fixture(name):
    """A recorded answer as it came."""
    return (FIXTURES / name).read_bytes()


def month(**changes):
    """The recorded month with top-level fields replaced."""
    document = json.loads(fixture("kli-inter-2026-09.json"))
    document.update(changes)
    return json.dumps(document).encode()


def test_a_code_is_the_climatological_indicative():
    pattern = re.compile(get_provider("SHMU").station_code_pattern)

    assert station_code(11936) == "SHMU-11936"
    assert station_of("SHMU-11936") == "11936"
    assert pattern.fullmatch("SHMU-11800")
    assert [station_of(code) for code in ("SHMU-1193", "SHMU-119360", "DMI-1")] == [
        None,
        None,
        None,
    ]


def test_the_layer_gives_each_station_at_its_point():
    stations = read_stations(fixture("climate-stations.json"), filename="s")

    assert [station.meteo_id for station in stations] == [
        "11800",
        "11903",
        "11936",
        "11968",
    ]
    javorina = stations[2]
    assert (javorina.name, javorina.altitude_m, javorina.wigos_id) == (
        "Tatranská Javorina",
        1017.0,
        "0-703-1-11020",
    )
    assert (javorina.latitude, javorina.longitude) == pytest.approx(
        (49.263889, 20.139444)
    )
    assert (javorina.type, javorina.running, javorina.monitoring_id) == (
        "KSA, DP",
        True,
        "11020",
    )
    entries = parse_shmu_stations(fixture("climate-stations.json"))
    assert [entry.station_code for entry in entries][:2] == ["SHMU-11800", "SHMU-11903"]
    assert {(entry.kind, entry.provider) for entry in entries} == {("meteo", "SHMU")}


@pytest.mark.parametrize(
    "change",
    [
        # ArcGIS says the answer is cut.
        {"exceededTransferLimit": True},
        # No feature.
        {"features": []},
        # A query the server refused.
        {"error": {"code": 400, "message": "Unable to complete operation."}},
    ],
)
def test_a_cut_empty_or_refused_layer_answer_is_refused(change):
    document = json.loads(fixture("climate-stations.json"))
    document.update(change)

    with pytest.raises(ObserwatorDataError) as error:
        read_stations(json.dumps(document).encode(), filename="stations.json")

    assert "stations.json" in str(error.value)


def test_a_layer_answer_as_long_as_its_limit_may_be_cut():
    document = json.loads(fixture("climate-stations.json"))
    feature = document["features"][0]
    document["features"] = [
        {**feature, "attributes": {**feature["attributes"], "meteo_id": 10_000 + n}}
        for n in range(STATION_LIMIT)
    ]

    with pytest.raises(ObserwatorDataError) as error:
        read_stations(json.dumps(document).encode(), filename="s")

    assert str(STATION_LIMIT) in str(error.value)


def test_a_repeated_station_is_refused():
    document = json.loads(fixture("climate-stations.json"))
    document["features"].append(document["features"][0])

    with pytest.raises(ObserwatorDataError):
        read_stations(json.dumps(document).encode(), filename="s")


def test_a_month_counts_its_rows():
    assert (
        read_month(fixture("kli-inter-2026-09.json"), year=2026, month=9, filename="f")
        == 60
    )


def test_a_month_of_other_days_or_counting_other_rows_is_refused():
    with pytest.raises(ObserwatorDataError) as other:
        read_month(fixture("kli-inter-2026-09.json"), year=2026, month=8, filename="f")
    with pytest.raises(ObserwatorDataError) as counted:
        read_month(
            month(statistics={"stations_count": 102, "records_count": 3060}),
            year=2026,
            month=9,
            filename="f",
        )
    with pytest.raises(ObserwatorDataError):
        read_month(month(data={}), year=2026, month=9, filename="f")

    assert "2026-08" in str(other.value)
    assert "3060" in str(counted.value)


def test_the_addresses_encode_the_spaces_of_a_months_name():
    assert month_url(2026, 9) == (
        "https://opendata.shmu.sk/meteorology/climate/recent/data/daily/2026-09/"
        "kli-inter%20-%202026-09.json"
    )
    assert stations_url() == (
        "https://arcgis.shmu.sk/arcgis/rest/services/public/SietKlimatologickychStanic"
        "/MapServer/0/query?where=1%3D1&outFields=%2A&outSR=4326"
        "&orderByFields=meteo_id&f=json"
    )
