"""
LVĢMC's parsers (`obserwator._parsing.lvgmc`, ADR-049) on answers recorded on 2026-12-12.

``hidro_stacijas.csv`` and ``meteo_stacijas.csv``: the two station lists as data.gov.lv
serves them (84 hydrological stations, the sea gauges among them, and 34
meteorological ones; UTF-8 with a BOM, every value quoted, an empty one a space).
``hidro_parametri.csv`` and ``meteo_parametri.csv``: the two parameter lists.
``hidro-HD073902-2026-11.json``: CKAN's answer to the month query of Zeļķi
(``LIMEN``, ``WTEMD``) for November 2026, cut to the hours of its first two and its
last day; ``hidro-RIKO99PA-2026-11.json``: Kolka's sea gauge (``SEDUT``, ``SEHL``) cut
to the first day; ``meteo-RIGASLU-2026-11.json``: Rīga's twelve hourly aggregates cut to
the first three hours. ``cap.json``: an answer CKAN cut at its 32,000 rows
(``records_truncated``), cut further to three; ``sql-error.json``: CKAN's answer 409 to
a query of an unknown column.
"""

import gzip
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from obserwator._parsing.lvgmc import (
    ARCHIVE_TABLES,
    hours,
    month_sql,
    month_url,
    packed,
    parameters_url,
    read_month,
    read_parameters,
    read_stations,
    station_code,
    station_id,
    stations_url,
)
from obserwator.datasets import get_dataset, get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_lvgmc_stations
from obserwator.variables import get_variable, source_codes

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "lvgmc"
HYDRO_MONTHS = "lv.lvgmc.hydro_hourly_archive"
METEO_MONTHS = "lv.lvgmc.meteo_hourly_archive"
ZELKI = "HD073902"
KOLKA = "RIKO99PA"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def listed(name: str, identifiers) -> bytes:
    """A recorded station list cut to some of its stations, header and BOM kept."""
    lines = fixture(name).decode("utf-8-sig").splitlines(keepends=True)
    rows = [line for line in lines[1:] if line.split(",")[0].strip('"') in identifiers]
    return ("\ufeff" + lines[0] + "".join(rows)).encode()


def answer(name: str, change=None) -> bytes:
    """A recorded month's answer, changed by ``change(document)``, in CKAN's form."""
    document = json.loads(fixture(name))
    if change is not None:
        change(document)
    return json.dumps(document).encode()


def read(content: bytes, station=ZELKI, month=11, kind="hydro"):
    return read_month(
        content, kind=kind, station=station, year=2026, month=month, filename="month"
    )


# --------------------------------------------------------------------------
# Codes and addresses
# --------------------------------------------------------------------------


def test_a_code_is_lvgmcs_identifier_and_nothing_else_is_one():
    assert station_code("HD073991") == "LVGMC-HD073991"
    assert station_id("LVGMC-RIGASLU") == "RIGASLU"
    assert station_id("LVGMC-SILI") == "SILI"
    for other in ("LVGMC-hd073991", "LVGMC-HD0739910", "LVGMC-ABC", "HD073991", None):
        assert station_id(other) is None


def test_every_listed_station_has_a_code_of_the_providers_grammar():
    hydro = read_stations(fixture("hidro_stacijas.csv"), kind="hydro", filename="h")
    meteo = read_stations(fixture("meteo_stacijas.csv"), kind="meteo", filename="m")
    grammar = re.compile(get_provider("LVGMC").station_code_pattern)

    assert (len(hydro), len(meteo)) == (84, 34)
    assert all(grammar.fullmatch(station_code(s.id)) for s in (*hydro, *meteo))
    # The sea stations both lists name have one code each.
    shared = {s.id for s in hydro} & {s.id for s in meteo}
    assert shared == {
        "DAUGAVGR",
        "RIKO99PA",
        "RILP99PA",
        "RIME99MS",
        "RISE99MS",
        "RIVE99PA",
    }


def test_the_lists_are_the_files_of_the_package_and_a_month_is_one_query():
    package = "https://data.gov.lv/dati/dataset/40d80be5-0c09-47c4-80f3-fad4bec19f33"
    assert stations_url("hydro") == (
        f"{package}/resource/93fd5e2c-20c4-496e-a920-ff29bda20383/download/"
        "hidro_stacijas.csv"
    )
    assert parameters_url("meteo") == (
        f"{package}/resource/38b462ac-08b9-4168-9d6e-cbaedc2e775d/download/"
        "meteo_parametri.csv"
    )
    # The hours that begin in the month: labels after its first 00:00, up to the next
    # month's (December's run into January).
    assert month_sql("meteo", "RIGASLU", 2026, 12) == (
        'SELECT "STATION_ID", "ABBREVIATION", "DATETIME", "VALUE" '
        f'FROM "{ARCHIVE_TABLES["meteo"]}" '
        "WHERE \"STATION_ID\" = 'RIGASLU' "
        "AND \"DATETIME\" > '2026-12-01T00:00:00' "
        "AND \"DATETIME\" <= '2027-01-01T00:00:00' "
        'ORDER BY "ABBREVIATION", "DATETIME"'
    )
    assert month_url("hydro", ZELKI, 2026, 11).startswith(
        "https://data.gov.lv/dati/api/3/action/datastore_search_sql?sql=SELECT%20"
    )
    # Only an identifier of the list goes into a query.
    with pytest.raises(ValueError):
        month_sql("hydro", "X' OR '1'='1", 2026, 11)


# --------------------------------------------------------------------------
# The station lists
# --------------------------------------------------------------------------


def test_a_station_list_gives_each_stations_facts_as_listed():
    hydro = read_stations(fixture("hidro_stacijas.csv"), kind="hydro", filename="h")
    meteo = read_stations(fixture("meteo_stacijas.csv"), kind="meteo", filename="m")

    first = hydro[0]
    assert (first.id, first.name, first.begin, first.end) == (
        "HD073991",
        "Liepājas ezers",
        date(2011, 9, 8),
        None,
    )
    assert (first.latitude, first.longitude, first.elevation, first.wmo) == (
        56.4853,
        21.0258,
        0.07,
        None,
    )
    riga = next(station for station in meteo if station.id == "RIGASLU")
    assert (riga.name, riga.wmo, riga.elevation) == ("Rīga Universitāte", "26422", 2.75)
    # An empty value is a space: no WMO number.
    assert next(s for s in meteo if s.id == "SILI").wmo is None
    # Every station operates: 3999.12.31 23:59:00 is no last day.
    assert {station.end for station in (*hydro, *meteo)} == {None}


def test_a_station_that_ended_has_its_last_day_and_operates_until_then():
    content = fixture("hidro_stacijas.csv").replace(
        b'"HD073991","Liep\xc4\x81jas ezers","2011.09.08 00:00:00","3999.12.31 23:59:00"',
        b'"HD073991","Liep\xc4\x81jas ezers","2011.09.08 00:00:00","2026-03-31"',
    )
    with pytest.raises(ObserwatorDataError) as caught:
        read_stations(content, kind="hydro", filename="h")
    assert 'the value "2026-03-31" of END_DATE' in str(caught.value)

    ended = read_stations(
        content.replace(b'"2026-03-31"', b'"2026.03.31 00:00:00"'),
        kind="hydro",
        filename="h",
    )[0]
    assert ended.end == date(2026, 3, 31)
    assert ended.operates(date(2025, 12, 12), date(2026, 12, 11))
    assert not ended.operates(date(2026, 4, 1), date(2026, 12, 11))


def test_a_list_of_the_other_family_or_of_no_stations_is_refused():
    with pytest.raises(ObserwatorDataError, match="WMO_ID"):
        read_stations(fixture("meteo_stacijas.csv"), kind="hydro", filename="m")
    with pytest.raises(ObserwatorDataError, match="WMO_ID"):
        read_stations(fixture("hidro_stacijas.csv"), kind="meteo", filename="h")
    with pytest.raises(ObserwatorDataError, match="STATION_ID"):
        read_stations(fixture("hidro_parametri.csv"), kind="hydro", filename="p")
    with pytest.raises(ObserwatorDataError, match="names no station"):
        read_stations(listed("hidro_stacijas.csv", ()), kind="hydro", filename="h")


def test_an_identifier_listed_twice_or_of_another_form_is_refused():
    one = listed("hidro_stacijas.csv", ("HD073991",))
    row = one.decode().splitlines(keepends=True)[1]

    with pytest.raises(ObserwatorDataError, match="twice: HD073991"):
        read_stations(one + row.encode(), kind="hydro", filename="h")
    with pytest.raises(ObserwatorDataError, match="hd07 is no identifier"):
        read_stations(one.replace(b'"HD073991"', b'"hd07"'), kind="hydro", filename="h")


def test_a_stored_list_reads_as_the_answer_and_the_header_tells_the_family():
    stored = packed(fixture("meteo_stacijas.csv"))

    entries = parse_lvgmc_stations(stored, filename="meteo_stacijas.csv.gz")

    assert len(entries) == 34
    assert {entry.kind for entry in entries} == {"meteo"}
    assert (entries[0].station_code, entries[0].provider) == ("LVGMC-KALNCIEM", "LVGMC")
    hydro = parse_lvgmc_stations(fixture("hidro_stacijas.csv"))
    assert {entry.kind for entry in hydro} == {"hydro"}
    assert (hydro[0].latitude, hydro[0].longitude) == (56.4853, 21.0258)


# --------------------------------------------------------------------------
# The parameter lists
# --------------------------------------------------------------------------


def test_the_parameters_lists_name_the_codes_and_units_of_the_archives():
    hydro = read_parameters(fixture("hidro_parametri.csv"), filename="h")
    meteo = read_parameters(packed(fixture("meteo_parametri.csv")), filename="m")

    assert [item.code for item in hydro] == ["LIMEN", "SEDUT", "SEHL", "WTEMD"]
    assert len(meteo) == 30
    # Each code a variable holds is in its variable's unit, as LVĢMC lists it.
    units = {item.code: item.unit for item in (*hydro, *meteo)}
    written = {"°C": "degC", "°": "deg"}
    for dataset in (HYDRO_MONTHS, METEO_MONTHS):
        for code, variable in source_codes("LVGMC", dataset).items():
            assert written.get(units[code], units[code]) == get_variable(variable).unit
            assert (
                get_dataset(dataset).variables[variable] == get_variable(variable).unit
            )


def test_a_parameter_list_without_its_columns_is_refused():
    with pytest.raises(ObserwatorDataError, match="ABBREVIATION"):
        read_parameters(fixture("hidro_stacijas.csv"), filename="h")


# --------------------------------------------------------------------------
# A station's month
# --------------------------------------------------------------------------


def test_a_month_gives_every_value_labelled_with_the_end_of_its_hour():
    readings = read(fixture("hidro-HD073902-2026-11.json"))

    assert len(readings) == 144
    first = readings[0]
    assert (first.code, first.end, first.value) == (
        "LIMEN",
        datetime(2026, 11, 1, 1, tzinfo=UTC),
        142.0,
    )
    assert first.start == datetime(2026, 11, 1, tzinfo=UTC)
    # The month's last hour, 23:00 to 23:59 of 30 November, is labelled 1 December.
    last = readings[-1]
    assert (last.code, last.end, last.start) == (
        "WTEMD",
        datetime(2026, 12, 1, tzinfo=UTC),
        datetime(2026, 11, 30, 23, tzinfo=UTC),
    )


def test_the_hours_of_a_month_are_its_variables_at_the_start_of_each_hour():
    codes = source_codes("LVGMC", HYDRO_MONTHS)
    river = hours(read(fixture("hidro-HD073902-2026-11.json")), codes)
    sea = hours(read(fixture("hidro-RIKO99PA-2026-11.json"), station=KOLKA), codes)

    assert list(river) == ["H", "T"]
    assert [moment.day for moment, _ in river["H"]] == [1] * 24 + [2] * 24 + [30] * 24
    assert river["H"][0] == (datetime(2026, 11, 1, tzinfo=UTC), 142.0)
    assert river["T"][-1] == (datetime(2026, 11, 30, 23, tzinfo=UTC), 1.0)
    # A sea gauge: its sea temperature is T, its sea level (SEHL) no variable.
    assert list(sea) == ["T"] and len(sea["T"]) == 24
    assert sea["T"][0] == (datetime(2026, 11, 1, tzinfo=UTC), 10.8)


def test_a_month_of_hourly_aggregates_reads_every_code():
    readings = read(
        fixture("meteo-RIGASLU-2026-11.json"), station="RIGASLU", kind="meteo"
    )

    assert len(readings) == 36
    assert {reading.code for reading in readings} == {
        "CCTMX",
        "HATMN",
        "HATMX",
        "HPRAB",
        "HPRSL",
        "HRLH",
        "HSNOW",
        "HTDRY",
        "HWDAV",
        "HWDMX",
        "HWNDS",
        "HWSMX",
    }
    points = hours(readings, source_codes("LVGMC", METEO_MONTHS))
    assert sorted(points) == sorted(source_codes("LVGMC", METEO_MONTHS).values())


def repeated(document, value):
    """Zeļķi's first row given once more, with ``value`` (the source repeating an hour)."""
    first = document["result"]["records"][0]
    document["result"]["records"].insert(1, {**first, "VALUE": value})


def test_a_repeated_hour_is_kept_and_given_once_or_without_a_value():
    same = read(answer("hidro-HD073902-2026-11.json", lambda d: repeated(d, 142)))
    other = read(answer("hidro-HD073902-2026-11.json", lambda d: repeated(d, 150)))
    codes = source_codes("LVGMC", HYDRO_MONTHS)

    # Every row is read: the file keeps the source's answer.
    assert len(same) == len(other) == 145
    first = datetime(2026, 11, 1, tzinfo=UTC)
    # The same value repeated is that value, once; values that differ are no value.
    assert hours(same, codes)["H"][:2] == [
        (first, 142.0),
        (datetime(2026, 11, 1, 1, tzinfo=UTC), 143.0),
    ]
    assert hours(other, codes)["H"][0] == (first, None)
    assert len(hours(other, codes)["H"]) == 72


def test_a_stored_month_reads_as_the_answer_and_a_null_is_no_value():
    def empty(document):
        document["result"]["records"][0]["VALUE"] = None

    stored = gzip.compress(answer("hidro-HD073902-2026-11.json", empty))

    readings = read(stored)

    assert readings[0].value is None and len(readings) == 144


def test_an_answer_cut_at_ckans_rows_is_refused():
    def cut(document):
        document["result"]["records_truncated"] = True

    with pytest.raises(ObserwatorDataError) as caught:
        read(answer("hidro-HD073902-2026-11.json", cut))
    assert "first 32000 rows (records_truncated)" in str(caught.value)
    with pytest.raises(ObserwatorDataError, match="records_truncated"):
        read(fixture("cap.json"))


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        # The answer of another station's query.
        (None, "another query"),
        # A row of another station in the answer of the query asked.
        (
            lambda document: document["result"]["records"][3].update(
                STATION_ID="HD073991"
            ),
            "of the station HD073991, not of HD073902",
        ),
        # An hour that began in October.
        (
            lambda document: document["result"]["records"][0].update(
                DATETIME="2026-11-01T00:00:00"
            ),
            "labelled 2026-11-01T00:00:00 does not begin in the month 2026-11",
        ),
        (
            lambda document: document["result"]["records"][0].update(VALUE="142"),
            "code, hour or value",
        ),
        (
            lambda document: document["result"]["records"][0].update(
                DATETIME="2026-11-01T01:30:00"
            ),
            "code, hour or value",
        ),
        (
            lambda document: document["result"]["fields"].pop(),
            "columns are STATION_ID, ABBREVIATION, DATETIME, not",
        ),
        (lambda document: document.update(success=False), "no success"),
    ],
)
def test_an_answer_of_another_query_station_or_hour_is_refused(change, problem):
    content = answer("hidro-HD073902-2026-11.json", change)
    station = "HD073991" if change is None else ZELKI

    with pytest.raises(ObserwatorDataError) as caught:
        read(content, station=station)

    assert problem in str(caught.value)


def test_ckans_refusal_and_bytes_of_no_answer_are_refused():
    with pytest.raises(ObserwatorDataError, match="no success"):
        read(fixture("sql-error.json"))
    with pytest.raises(ObserwatorDataError, match="no JSON"):
        read(b"<html>")
    with pytest.raises(ObserwatorDataError, match="gzip"):
        read(b"\x1f\x8b\x08broken")
