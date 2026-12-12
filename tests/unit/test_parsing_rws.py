"""
RWS's parsers (`obserwator._parsing.rws`, ADR-055) on answers recorded on 2026-12-12.

``catalogue.json``: RWS's catalogue cut to five locations of its 2,492 with their links
and Aquo metadata: Lobith Tolkamer (water level and discharge), Haghorst (discharge
only), Andel Maas (water level only), the 4e Petroleumhaven (neither) and a beach
location of a 62-character code, given a link to water level here to show that a code
outside Obserwator's grammar is left out. ``counts-lobith.json``: Lobith's counts of
water level and discharge by year from 1700 (25 series, levels from 1824).
``months-lobith-wathte-1950.json`` and ``year-lobith-wathte-1950.json``: its counts of
1950's water level by month and by year; ``wathte-lobith-1950.json``: that year's 365
daily values (``Definitief``); ``wathte-lobith-2026-12-10.json``: one day of 145
10-minute values (``Ongecontroleerd``); ``refused-location.json``: RWS's refusal of an
unknown location (HTTP 400).
"""

import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from obserwator._parsing.rws import (
    ZONE,
    catalogue_body,
    counts_body,
    merged,
    observations_body,
    packed,
    period,
    read_counts,
    read_locations,
    read_observations,
    read_refusal,
    station_code,
)
from obserwator.datasets import STATION_CODE_PATTERN, get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_rws_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rws"
LOBITH = "lobith.bovenrijn.tolkamer"
YEAR_1950 = period(date(1950, 1, 1), date(1950, 12, 31))


def fixture(name):
    """A recorded answer as it came."""
    return (FIXTURES / name).read_bytes()


def test_a_code_is_the_locations_code_within_obserwators_grammar():
    own = re.compile(get_provider("RWS").station_code_pattern)
    every = re.compile(STATION_CODE_PATTERN)
    long = "helmond.zuidwillemsvaart.inlaatnieuweaa.kleprechts"

    codes = [station_code(name) for name in (LOBITH, long, f"{long[:-1]}s2")]

    assert codes[0] == "RWS-lobith_bovenrijn_tolkamer"
    # A code longer than 32 keeps 23 characters and 8 of its SHA-256: still distinct.
    assert codes[1].startswith("RWS-helmond_zuidwillemsvaar_") and len(codes[1]) == 36
    assert len(set(codes)) == 3
    assert all(own.fullmatch(code) and every.fullmatch(code) for code in codes)


def test_the_catalogue_gives_the_locations_of_level_or_discharge_by_code():
    locations = read_locations(fixture("catalogue.json"), filename="catalogue.json")

    assert [(item.code, item.quantities) for item in locations] == [
        ("andel.maas", ("WATHTE",)),
        ("haghorst", ("Q",)),
        (LOBITH, ("WATHTE", "Q")),
    ]
    lobith = locations[-1]
    assert (lobith.name, lobith.latitude, lobith.longitude) == (
        "Lobith, Bovenrijn, Tolkamer",
        51.8495,
        6.1024,
    )
    stations = parse_rws_stations(packed(fixture("catalogue.json")))
    assert [(entry.kind, entry.station_code) for entry in stations][-1] == (
        "hydro",
        "RWS-lobith_bovenrijn_tolkamer",
    )


@pytest.mark.parametrize(
    "content",
    [
        b"<html>",
        b"[]",
        b'{"Succesvol": false, "Foutmelding": "Geen gegevens"}',
        b'{"Succesvol": true, "LocatieLijst": []}',
    ],
)
def test_bytes_of_no_catalogue_are_refused(content):
    with pytest.raises(ObserwatorDataError):
        read_locations(content, filename="x")


def test_a_link_to_a_location_the_catalogue_lacks_is_refused():
    document = json.loads(fixture("catalogue.json"))
    document["AquoMetadataLocatieLijst"].append(
        {"AquoMetaData_MessageID": 292, "Locatie_MessageID": 1}
    )

    with pytest.raises(ObserwatorDataError, match="link"):
        read_locations(json.dumps(document).encode(), filename="x")


def test_the_counts_name_the_years_with_values_of_each_quantity():
    counts = read_counts(fixture("counts-lobith.json"), location=LOBITH, filename="x")

    levels = counts.years("WATHTE")
    assert (levels[0], levels[-1], len(levels)) == (1824, 2026, 194)
    assert 1825 not in levels
    assert counts.years("Q")[0] == 1901
    # Several series a year: 10-minute values and daily means of discharge alike.
    assert (counts.total("WATHTE", 2024), counts.total("Q", 2024)) == (52704, 77556)


def test_counts_by_month_and_by_year_give_the_same_fingerprint():
    months = read_counts(
        fixture("months-lobith-wathte-1950.json"), location=LOBITH, filename="m"
    )
    year = read_counts(
        fixture("year-lobith-wathte-1950.json"), location=LOBITH, filename="y"
    )

    assert months.months("WATHTE", 1950) == {
        1: 31,
        2: 28,
        3: 31,
        4: 30,
        5: 31,
        6: 30,
        7: 31,
        8: 31,
        9: 30,
        10: 31,
        11: 30,
        12: 31,
    }
    assert months.fingerprint("WATHTE", 1950) == year.fingerprint("WATHTE", 1950)
    moved = json.loads(fixture("year-lobith-wathte-1950.json"))
    moved["AantalWaarnemingenPerPeriodeLijst"][0]["AantalMetingenPerPeriodeLijst"][0][
        "AantalMetingen"
    ] = 364
    changed = read_counts(json.dumps(moved).encode(), location=LOBITH, filename="y")
    assert changed.fingerprint("WATHTE", 1950) != year.fingerprint("WATHTE", 1950)


def test_counts_of_another_location_are_refused():
    with pytest.raises(ObserwatorDataError, match="haghorst"):
        read_counts(fixture("counts-lobith.json"), location="haghorst", filename="x")


def test_a_year_counts_its_values_by_status():
    tally = read_observations(
        packed(fixture("wathte-lobith-1950.json")),
        location=LOBITH,
        quantity="WATHTE",
        start=YEAR_1950[0],
        end=YEAR_1950[1],
        filename="x",
    )
    day = read_observations(
        fixture("wathte-lobith-2026-12-10.json"),
        location=LOBITH,
        quantity="WATHTE",
        start=datetime(2026, 12, 10, tzinfo=ZONE),
        end=datetime(2026, 12, 11, tzinfo=ZONE),
        filename="x",
    )

    assert (tally.values, tally.series, dict(tally.statuses)) == (
        365,
        1,
        {"Definitief": 365},
    )
    assert (day.values, dict(day.statuses)) == (145, {"Ongecontroleerd": 145})


@pytest.mark.parametrize(
    ("location", "quantity", "start", "end", "problem"),
    [
        ("haghorst", "WATHTE", *YEAR_1950, "haghorst"),
        (LOBITH, "Q", *YEAR_1950, "lobith"),
        (LOBITH, "WATHTE", *period(date(1950, 2, 1), date(1950, 12, 31)), "outside"),
    ],
)
def test_values_of_another_location_quantity_or_period_are_refused(
    location, quantity, start, end, problem
):
    with pytest.raises(ObserwatorDataError, match=problem):
        read_observations(
            fixture("wathte-lobith-1950.json"),
            location=location,
            quantity=quantity,
            start=start,
            end=end,
            filename="x",
        )


def test_a_period_holds_its_last_day_to_its_last_millisecond():
    start, end = period(date(2024, 1, 1), date(2024, 12, 31))
    body = observations_body(LOBITH, "WATHTE", start, end)

    assert body["Periode"] == {
        "Begindatumtijd": "2024-01-01T00:00:00.000+01:00",
        "Einddatumtijd": "2024-12-31T23:59:59.999+01:00",
    }
    assert body["AquoPlusWaarnemingMetadata"]["AquoMetadata"]["ProcesType"] == "meting"
    counts = counts_body(LOBITH, ("WATHTE", "Q"), start, end, grouping="Maand")
    assert [item["Grootheid"]["Code"] for item in counts["AquoMetadataLijst"]] == [
        "WATHTE",
        "Q",
    ]
    assert set(catalogue_body()["CatalogusFilter"]) >= {"Grootheden", "ProcesTypes"}


def test_answers_of_consecutive_periods_merge_into_one():
    one = fixture("wathte-lobith-1950.json")
    two = fixture("wathte-lobith-2026-12-10.json")

    document = json.loads(merged([one, two]))

    assert document["Succesvol"] is True
    assert [len(item["MetingenLijst"]) for item in document["WaarnemingenLijst"]] == [
        365,
        145,
    ]


def test_a_refusal_gives_rws_text_as_json_or_plain():
    assert read_refusal(fixture("refused-location.json")).startswith(
        "Locatie 'nonexistent.location' niet gevonden."
    )
    assert read_refusal(b"Het parsen van 'Begindatumtijd' is mislukt.") == (
        "Het parsen van 'Begindatumtijd' is mislukt."
    )
