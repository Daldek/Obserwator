"""
FMI's parsers (`obserwator._parsing.fmi`, ADR-048) on answers recorded on 2026-12-08.

``ef-stations.xml``: seven stations cut from the answer of ``fmi::ef::stations`` from
1829 (2,792 stations): a mareograph (Kemi Ajos) and an air-quality station (Helsinki
Kallio 2), both of no weather network; Parainen Utö (six networks), Houtskari Hyppeis
(a precipitation station closed in 2008), Helsinki-Vantaa (its ICAO code), Helsinki
Kaisaniemi (from 1844) and Helsingin majakka (an automatic station closed on
2025-10-24). ``daily-*.xml``: a station's year of ``rrday``, ``tday``, ``snow``,
``tmin`` and ``tmax``: Kaisaniemi's 2025, Uusikaupunki Itätulli's 2025 (a
precipitation station: no temperature), Lohja Leppäkorpi's 1960 (before its first
day: an empty collection). ``refused-*.xml``: the exception reports of an unknown
``fmisid`` and of a year before the query's lower limit.
"""

from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing.fmi import (
    DAILY_PARAMETERS,
    FIRST_YEAR,
    daily_url,
    packed,
    plain,
    read_daily,
    read_refusal,
    read_stations,
    station_code,
    station_fmisid,
    stations_url,
)
from obserwator.datasets import get_dataset
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_fmi_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "fmi"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# --------------------------------------------------------------------------
# Codes and addresses
# --------------------------------------------------------------------------


def test_a_code_is_the_fmisid_and_nothing_else_is_one():
    assert station_code(100971) == "FMI-100971"
    assert station_fmisid("FMI-100971") == 100971
    for other in ("FMI-0100971", "FMI-12345678", "SYKE-100971", "100971", None):
        assert station_fmisid(other) is None


def test_the_addresses_ask_the_stored_queries_from_the_daily_lower_limit():
    assert stations_url() == (
        "https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
        "&storedquery_id=fmi::ef::stations&starttime=1829-01-01T00:00:00Z"
    )
    assert daily_url(100971, 2025) == (
        "https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
        "&storedquery_id=fmi::observations::weather::daily::multipointcoverage"
        "&fmisid=100971&starttime=2025-01-01T00:00:00Z&endtime=2025-12-31T00:00:00Z"
        "&parameters=rrday,tday,snow,tmin,tmax"
    )
    # The registry's first year is the query's lower limit.
    assert get_dataset("fi.fmi.daily_archive").first_year == FIRST_YEAR == 1829


# --------------------------------------------------------------------------
# The station list
# --------------------------------------------------------------------------


def test_the_list_gives_every_station_with_its_period_and_networks():
    stations = {
        item.fmisid: item
        for item in read_stations(fixture("ef-stations.xml"), filename="x")
    }

    assert sorted(stations) == [
        100539,
        100662,
        100908,
        100912,
        100968,
        100971,
        101003,
    ]
    kaisaniemi = stations[100971]
    assert (kaisaniemi.name, kaisaniemi.wmo, kaisaniemi.region) == (
        "Helsinki Kaisaniemi",
        "02978",
        "Helsinki",
    )
    assert (kaisaniemi.latitude, kaisaniemi.longitude) == (60.17523, 24.94459)
    assert (kaisaniemi.first, kaisaniemi.last) == (date(1844, 7, 1), None)
    assert kaisaniemi.running and kaisaniemi.weather
    assert dict(kaisaniemi.networks) == {
        121: "Automaattinen sääasema",
        123: "Ilmastoasema",
    }
    assert stations[100968].icao == "EFHK"
    # A closed station's last day, a time of day dropped.
    assert stations[100912].last == date(2008, 8, 1)
    assert stations[101003].last == date(2025, 10, 24)
    assert not stations[101003].running
    # A mareograph and an air-quality station are of no weather network.
    assert not stations[100539].weather and not stations[100662].weather


def test_the_public_parser_gives_the_meteorological_stations_by_fmisid():
    entries = parse_fmi_stations(packed(fixture("ef-stations.xml")))

    assert [entry.station_code for entry in entries] == [
        "FMI-100908",
        "FMI-100912",
        "FMI-100968",
        "FMI-100971",
        "FMI-101003",
    ]
    assert {(entry.kind, entry.provider) for entry in entries} == {("meteo", "FMI")}
    assert (entries[3].name, entries[3].latitude, entries[3].longitude) == (
        "Helsinki Kaisaniemi",
        60.17523,
        24.94459,
    )


@pytest.mark.parametrize(
    "content",
    [
        b"<html/>",
        b"not xml",
        b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"/>',
        b"\x1f\x8bbroken",
    ],
)
def test_bytes_of_no_station_list_are_a_data_error(content):
    with pytest.raises(ObserwatorDataError) as caught:
        read_stations(content, filename="ef-stations.xml")

    assert caught.value.details["file"] == "ef-stations.xml"


@pytest.mark.parametrize("fmisid", ["Kaisaniemi", "²", "0"])
def test_a_station_without_its_fmisid_is_a_data_error(fmisid):
    content = fixture("ef-stations.xml").replace(
        b'fmisid">100971<', f'fmisid">{fmisid}<'.encode()
    )

    with pytest.raises(ObserwatorDataError, match="fmisid"):
        read_stations(content, filename="x")


# --------------------------------------------------------------------------
# A station's year
# --------------------------------------------------------------------------


def test_a_year_is_every_day_of_it_with_each_parameter_as_published():
    days = read_daily(
        packed(fixture("daily-100971-2025.xml")), fmisid=100971, year=2025, filename="x"
    )

    assert len(days) == 365
    assert (days[0].day, days[-1].day) == (date(2025, 1, 1), date(2025, 12, 31))
    assert dict(days[0].values) == {
        "rrday": 4.9,
        "tday": -1.5,
        "snow": 3.0,
        "tmin": -3.5,
        "tmax": 0.6,
    }
    # -1 is FMI's day without precipitation, kept as published (ADR-048 D5).
    assert days[1].values["rrday"] == -1.0
    assert set(days[0].values) == set(DAILY_PARAMETERS)


def test_nan_is_a_missing_value():
    days = read_daily(
        fixture("daily-101049-2025.xml"), fmisid=101049, year=2025, filename="x"
    )

    # A precipitation station measures no temperature.
    assert {days[0].values[name] for name in ("tday", "tmin", "tmax")} == {None}
    assert days[0].values["snow"] == 2.0


def test_a_year_without_values_is_an_empty_collection():
    assert (
        read_daily(
            fixture("daily-100963-1960.xml"), fmisid=100963, year=1960, filename="x"
        )
        == ()
    )


@pytest.mark.parametrize(
    ("fmisid", "year", "problem"),
    [(100908, 2025, "100971"), (100971, 2024, "2024")],
)
def test_an_answer_of_another_station_or_year_is_a_data_error(fmisid, year, problem):
    with pytest.raises(ObserwatorDataError, match=problem):
        read_daily(
            fixture("daily-100971-2025.xml"), fmisid=fmisid, year=year, filename="x"
        )


def test_other_parameters_or_a_short_tuple_list_are_a_data_error():
    content = fixture("daily-100971-2025.xml")
    other = content.replace(b'name="snow"', b'name="TG_PT12H_min"')
    short = content.replace(b"4.9 -1.5 3.0 -3.5 0.6", b"4.9 -1.5 3.0 -3.5")

    with pytest.raises(ObserwatorDataError, match="TG_PT12H_min"):
        read_daily(other, fmisid=100971, year=2025, filename="x")
    with pytest.raises(ObserwatorDataError, match="doubleOrNilReasonTupleList"):
        read_daily(short, fmisid=100971, year=2025, filename="x")


def test_the_stored_bytes_are_the_answer_and_always_the_same():
    answer = fixture("daily-100971-2025.xml")

    assert packed(answer) == packed(answer)
    assert plain(packed(answer)) == answer
    assert plain(answer) == answer


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


def test_a_refusal_gives_its_texts_without_the_request():
    unknown = read_refusal(fixture("refused-unknown-fmisid.xml"))
    early = read_refusal(fixture("refused-lower-limit.xml"))

    assert unknown is not None and early is not None
    assert (unknown.code, unknown.texts) == (
        "OperationParsingFailed",
        ("Unknown 'fmisid' value!",),
    )
    assert unknown.unknown_station
    assert early.texts == (
        (
            "Value '1800-Jan-01 00:00:00' is out of the allowed range "
            "(lowerLimit=1829-Jan-01 00:00:00)"
        ),
    )
    assert not early.unknown_station


def test_bytes_of_no_exception_report_are_no_refusal():
    assert read_refusal(fixture("daily-100963-1960.xml")) is None
    assert read_refusal(b"Bad Request") is None
