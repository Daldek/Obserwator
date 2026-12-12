"""
SGU's parsers (`obserwator._parsing.sgu`, ADR-050) on answers recorded on 2026-12-12.

``stationer.json``: five of the 1,568 wells cut from the collection ``stationer`` (its
counts set to the wells kept): Ringarum_2 (``1000_2``, height system unknown),
Landvetter_2 (``100_2``, closed on 2006-10-12), Varberg_2 (``13_2``, from 1959,
RH2000), ``6_1`` (closed, without a point) and Rumskulla-Stångån (``EFD-314-K``, a
code of the wells of 2025 on). ``nivaer-1000_2.json`` and ``nivaer-100_2.json``: the
whole records of Ringarum_2 (80 rows) and Landvetter_2 (32 rows) as answered.
"""

import json
import re
from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing.sgu import (
    LIMIT,
    levels_url,
    packed,
    plain,
    read_levels,
    read_stations,
    station_code,
    station_of,
    stations_url,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_sgu_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sgu"


def fixture(name):
    """A recorded answer as it came."""
    return (FIXTURES / name).read_bytes()


def answer(name, **changes):
    """A recorded answer with top-level fields replaced."""
    document = json.loads(fixture(name))
    document.update(changes)
    return json.dumps(document).encode()


def test_a_code_is_the_wells_platsbeteckning():
    pattern = re.compile(get_provider("SGU").station_code_pattern)

    assert station_code("13_2") == "SGU-13_2"
    assert station_of("SGU-EFD-314-K") == "EFD-314-K"
    assert all(pattern.fullmatch(code) for code in ("SGU-13_2", "SGU-EFD-314-K"))
    assert [station_of(code) for code in ("SGU-13", "SGU-efd-314-k", "SMHI-M1")] == [
        None,
        None,
        None,
    ]


def test_the_collection_gives_every_well_closed_ones_too():
    wells = {
        item.well: item
        for item in read_stations(fixture("stationer.json"), filename="s")
    }

    assert list(wells) == ["1000_2", "100_2", "13_2", "6_1", "EFD-314-K"]
    varberg = wells["13_2"]
    assert (varberg.name, varberg.first, varberg.last, varberg.running) == (
        "Varberg_2",
        date(1959, 4, 24),
        None,
        True,
    )
    assert (
        varberg.reference_level_m,
        varberg.height_system,
        varberg.pipe_height_m,
    ) == (
        27.879,
        "RH2000",
        1.15,
    )
    assert (varberg.latitude, varberg.longitude) == (57.15116523, 12.4437502)
    landvetter = wells["100_2"]
    assert (landvetter.last, landvetter.running) == (date(2006, 10, 12), False)
    assert (wells["6_1"].latitude, wells["6_1"].longitude) == (None, None)
    assert wells["EFD-314-K"].reference_level_m is None
    entries = parse_sgu_stations(fixture("stationer.json"))
    assert [entry.station_code for entry in entries][:2] == ["SGU-1000_2", "SGU-100_2"]
    assert {(entry.kind, entry.provider) for entry in entries} == {
        ("groundwater", "SGU")
    }


def test_a_stored_answer_reads_as_the_answer():
    raw = fixture("stationer.json")

    assert read_stations(packed(raw), filename="s") == read_stations(raw, filename="s")
    assert plain(packed(raw)) == raw
    assert packed(raw) == packed(raw)


@pytest.mark.parametrize(
    "change",
    [
        # Fewer wells than the collection matched.
        {"numberMatched": 1568},
        # No well.
        {"features": [], "numberMatched": 0},
        {"type": "Feature"},
    ],
)
def test_a_cut_empty_or_foreign_collection_is_refused(change):
    with pytest.raises(ObserwatorDataError) as error:
        read_stations(answer("stationer.json", **change), filename="stationer.json")

    assert "stationer.json" in str(error.value)


def test_a_repeated_well_is_refused():
    document = json.loads(fixture("stationer.json"))
    document["features"].append(document["features"][0])
    document["numberMatched"] = len(document["features"])

    with pytest.raises(ObserwatorDataError):
        read_stations(json.dumps(document).encode(), filename="s")


def test_a_wells_record_counts_its_rows():
    assert read_levels(fixture("nivaer-1000_2.json"), well="1000_2", filename="f") == 80
    assert (
        read_levels(packed(fixture("nivaer-100_2.json")), well="100_2", filename="f")
        == 32
    )
    empty = answer("nivaer-100_2.json", features=[], numberMatched=0)
    assert read_levels(empty, well="100_2", filename="f") == 0


def test_rows_of_another_well_are_refused():
    with pytest.raises(ObserwatorDataError) as error:
        read_levels(fixture("nivaer-1000_2.json"), well="100_2", filename="f")

    assert "1000_2" in str(error.value)


def test_an_answer_cut_by_its_counts_or_as_long_as_the_limit_is_refused():
    document = json.loads(fixture("nivaer-1000_2.json"))
    document["features"] = document["features"][:1] * LIMIT
    document["numberMatched"] = LIMIT

    with pytest.raises(ObserwatorDataError) as full:
        read_levels(json.dumps(document).encode(), well="1000_2", filename="f")
    with pytest.raises(ObserwatorDataError) as fewer:
        read_levels(
            answer("nivaer-1000_2.json", numberMatched=81), well="1000_2", filename="f"
        )

    assert str(LIMIT) in str(full.value)
    assert "81" in str(fewer.value)


def test_a_well_is_asked_by_a_filter_of_its_platsbeteckning_only():
    assert levels_url("13_2") == (
        "https://api.sgu.se/oppnadata/grundvattennivaer-observerade/ogc/features/v1"
        "/collections/nivaer/items?f=json&filter=platsbeteckning%3D%2713_2%27"
        "&limit=50000"
    )
    assert stations_url().endswith("/collections/stationer/items?f=json&limit=10000")
    with pytest.raises(ValueError):
        levels_url("13_2' OR '1'='1")
