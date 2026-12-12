"""
RMI's parsers (`obserwator._parsing.rmi`, ADR-054) on answers recorded on 2026-12-12.

``aws-stations.json``: the list of the automatic weather stations (``aws:aws_station``,
14 stations from Dourbes of 1999-12-19 to De Haan of 2025-03-06, its code of 8 digits,
all running). ``synop-stations.json``: the list of the synoptic stations
(``synop:synop_station``, 30 versions of 29 codes: Uccle's 6447 twice, the farm closed on
2003-11-30 and the station of 2003-12-01, and 6446 of 2001-08-23 to 2003-12-09). Both
ordered by ``code`` and ``date_begin``, as asked. ``aws_1day-6455-2000.json.gz``:
Dourbes' days of 2000 (16, from 2000-12-16, none validated); ``aws_1day-6455-1999.json``:
its 1999, an empty collection; ``synop_data-6447-1952.json``: the first 16 of the 2,928
observations of Uccle's 1952 (three-hourly), its counts set to 16.
``refused-layer.xml``: RMI's refusal of a layer it lacks (HTTP 400).
"""

import gzip
import json
import re
from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing.rmi import (
    COUNT,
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
from obserwator.parsers import parse_rmi_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rmi"


def fixture(name):
    """A recorded answer as it came (a ``.gz`` fixture unpacked)."""
    data = (FIXTURES / name).read_bytes()
    return gzip.decompress(data) if name.endswith(".gz") else data


def answer(name, **changes):
    """A recorded answer as a document, its top-level fields changed."""
    return {**json.loads(fixture(name)), **changes}


def encoded(document):
    return json.dumps(document).encode()


def test_a_code_names_the_workspace_and_keeps_rmis_digits():
    pattern = re.compile(get_provider("RMI").station_code_pattern)

    assert station_code("aws", "6447") == "RMI-A6447"
    assert station_code("synop", "6447") == "RMI-S6447"
    assert station_of("RMI-A10101002") == ("aws", "10101002")
    assert station_of("RMI-S6400") == ("synop", "6400")
    assert all(pattern.fullmatch(code) for code in ("RMI-A6447", "RMI-A10101002"))
    assert [
        station_of(code)
        for code in (
            "RMI-6447",
            "RMI-X6447",
            "RMI-A644",
            "RMI-A123456789",
            "DMI-M06180",
        )
    ] == [None] * 5


def test_a_station_is_its_current_version_with_the_days_of_all_versions():
    stations = {
        item.code: item
        for item in read_stations(fixture("synop-stations.json"), filename="s")
    }

    assert len(stations) == 29
    uccle = stations["6447"]
    # The station of 2003-12-01, not the farm it replaced; its days span both.
    assert (uccle.name, uccle.wigos_id, uccle.altitude_m) == (
        "UCCLE-UKKEL",
        "0-20000-0-06447",
        100.6,
    )
    assert (uccle.latitude, uccle.longitude) == (50.796862, 4.357871)
    assert (uccle.first, uccle.last, uccle.versions, uccle.running) == (
        date(1952, 1, 1),
        None,
        2,
        True,
    )
    closed = stations["6446"]
    assert (closed.first, closed.last, closed.running) == (
        date(2001, 8, 23),
        date(2003, 12, 9),
        False,
    )


def test_the_lists_give_meteorological_stations_ordered_by_code():
    aws = parse_rmi_stations(fixture("aws-stations.json"))
    synop = parse_rmi_stations(packed(fixture("synop-stations.json")))

    # By the number of the code: De Haan's eight digits come last.
    assert [entry.station_code for entry in aws][:2] == ["RMI-A6414", "RMI-A6418"]
    assert aws[-1].station_code == "RMI-A10101002"
    assert {(entry.kind, entry.provider) for entry in aws + synop} == {("meteo", "RMI")}
    assert [entry.station_code for entry in synop][:2] == ["RMI-S6400", "RMI-S6407"]
    assert len(synop) == 29


def test_a_stored_list_reads_as_the_answer():
    data = fixture("aws-stations.json")

    assert read_stations(packed(data), filename="s") == read_stations(
        data, filename="s"
    )
    assert plain(packed(data)) == data
    assert packed(data) == packed(data)


def _list_of(features):
    document = answer("aws-stations.json", features=features)
    count = len(features)
    return encoded({**document, "numberMatched": count, "numberReturned": count})


@pytest.mark.parametrize(
    "change",
    [
        # Rows of a data layer, not of a station list.
        lambda feature: {**feature, "id": "aws_1day.fid--1"},
        lambda feature: {
            **feature,
            "properties": {**feature["properties"], "code": "x"},
        },
        lambda feature: {**feature, "properties": None},
    ],
)
def test_features_of_no_station_list_are_refused(change):
    features = answer("aws-stations.json")["features"]

    with pytest.raises(ObserwatorDataError) as error:
        read_stations(_list_of([change(features[0])]), filename="stations.json")

    assert "stations.json" in str(error.value)


def test_a_list_without_stations_or_of_both_workspaces_is_refused():
    aws = answer("aws-stations.json")["features"]
    synop = answer("synop-stations.json")["features"]

    for features in ([], [aws[0], synop[0]]):
        with pytest.raises(ObserwatorDataError):
            read_stations(_list_of(features), filename="stations.json")
    with pytest.raises(ObserwatorDataError):
        read_stations(b"<html/>", filename="stations.json")


def test_a_year_counts_its_rows_and_those_rmi_has_not_validated():
    days = read_observations(
        packed(fixture("aws_1day-6455-2000.json.gz")),
        code="6455",
        year=2000,
        filename="f",
    )
    synop = read_observations(
        fixture("synop_data-6447-1952.json"), code="6447", year=1952, filename="f"
    )
    empty = read_observations(
        fixture("aws_1day-6455-1999.json"), code="6455", year=1999, filename="f"
    )

    assert (days.rows, days.unvalidated) == (16, 16)
    # SYNOP's rows carry no flags.
    assert (synop.rows, synop.unvalidated) == (16, 0)
    assert (empty.rows, empty.unvalidated) == (0, 0)


def _flags(properties, **flags):
    return {**properties, "qc_flags": json.dumps({"validated": flags})}


@pytest.mark.parametrize(
    ("change", "unvalidated"),
    [
        # Every value given is validated.
        (lambda p: _flags(p, TEMP_AVG=True, PRESSURE=True), 0),
        # A value not given (null) awaits no validation.
        (lambda p: _flags({**p, "pressure": None}, TEMP_AVG=True, PRESSURE=False), 0),
        (lambda p: _flags(p, TEMP_AVG=True, PRESSURE=False), 1),
        (lambda p: {**p, "qc_flags": None}, 0),
    ],
)
def test_a_row_is_unvalidated_when_a_value_it_gives_is_flagged_false(
    change, unvalidated
):
    document = answer("aws_1day-6455-2000.json.gz")
    feature = document["features"][0]
    document["features"] = [{**feature, "properties": change(feature["properties"])}]
    document["numberMatched"] = document["numberReturned"] = 1

    year = read_observations(encoded(document), code="6455", year=2000, filename="f")

    assert (year.rows, year.unvalidated) == (1, unvalidated)


@pytest.mark.parametrize("flags", ["{not json", '{"checked": {}}', 7])
def test_flags_that_cannot_be_read_are_refused(flags):
    document = answer("aws_1day-6455-2000.json.gz")
    feature = document["features"][0]
    properties = {**feature["properties"], "qc_flags": flags}
    document["features"] = [{**feature, "properties": properties}]
    document["numberMatched"] = document["numberReturned"] = 1

    with pytest.raises(ObserwatorDataError):
        read_observations(encoded(document), code="6455", year=2000, filename="f")


@pytest.mark.parametrize(("code", "year"), [("6447", 2000), ("6455", 2001)])
def test_a_row_of_another_station_or_year_is_refused(code, year):
    with pytest.raises(ObserwatorDataError):
        read_observations(
            fixture("aws_1day-6455-2000.json.gz"), code=code, year=year, filename="f"
        )


@pytest.mark.parametrize(
    "counts",
    [
        # The query matched more than the answer holds: the WFS's paging.
        {"numberMatched": 17},
        # The counts agree but not with the features.
        {"numberMatched": 15, "numberReturned": 15},
        # GeoServer did not count the matches.
        {"numberMatched": "unknown"},
        {"numberMatched": None},
    ],
)
def test_an_answer_that_may_be_cut_is_refused(counts):
    document = answer("aws_1day-6455-2000.json.gz", **counts)

    with pytest.raises(ObserwatorDataError) as error:
        read_observations(encoded(document), code="6455", year=2000, filename="f")

    assert "may be cut" in str(error.value)


def test_an_answer_of_as_many_rows_as_asked_is_refused():
    document = answer("aws_1day-6455-2000.json.gz")
    document["features"] = document["features"][:1] * COUNT
    document["numberMatched"] = document["numberReturned"] = COUNT

    with pytest.raises(ObserwatorDataError) as error:
        read_observations(encoded(document), code="6455", year=2000, filename="f")

    assert str(COUNT) in str(error.value)


def test_a_year_asks_its_instants_and_a_list_every_version():
    assert observations_url("aws:aws_1day", "6447", 2025) == (
        "https://opendata.meteo.be/service/ows?service=WFS&version=2.0.0"
        "&request=GetFeature&typeNames=aws:aws_1day&outputFormat=application/json"
        "&count=100000&sortBy=timestamp&CQL_FILTER=code%3D6447+AND+timestamp+DURING"
        "+2025-01-01T00:00:00Z/2025-12-31T23:59:59Z"
    )
    assert stations_url("synop") == (
        "https://opendata.meteo.be/service/ows?service=WFS&version=2.0.0"
        "&request=GetFeature&typeNames=synop:synop_station"
        "&outputFormat=application/json&count=100000&sortBy=code,date_begin"
    )


def test_a_refusal_gives_rmis_exception_text():
    assert read_refusal(fixture("refused-layer.xml")) == (
        "Feature type aws:aws_2day unknown"
    )
    assert read_refusal(packed(fixture("refused-layer.xml"))) == (
        "Feature type aws:aws_2day unknown"
    )
    assert read_refusal(b"<html/>") is None
    assert read_refusal(b"{}") is None
