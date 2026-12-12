"""
LGT's parsers (`obserwator._parsing.lgt`, ADR-049) on its CSV export recorded 2026-12-12.

``PozeminioVandensLygis.csv``: the export of data.gov.lt cut to the 14 rows of three
points, in the export's order and form (CRLF, Spinta's columns first): Margiai (837,
without a borehole number; 2020-01-03 to 2020-01-06, each day twice), Ukmergės MS
(35965, the export's last row with the cursor ``_page.next``) and Semeliškių VMS (35997,
water above the ground on three of its days, 2022-02-21 three times).
"""

import gzip
import re
from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing.lgt import (
    EXPORT_URL,
    daily_records,
    lks94_to_wgs84,
    packed,
    plain,
    read_export,
    station_code,
    station_point,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_lgt_stations
from obserwator.variables import source_codes

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "lgt"
EXPORT = "PozeminioVandensLygis.csv"
LEVELS = "lt.lgt.groundwater_levels"


def fixture(name: str = EXPORT) -> bytes:
    return (FIXTURES / name).read_bytes()


def changed(old: str, new: str, count: int = 1) -> bytes:
    """The recorded export with a text of its rows replaced."""
    return fixture().decode().replace(old, new, count).encode()


def test_a_code_is_the_points_number_and_nothing_else_is_one():
    pattern = get_provider("LGT").station_code_pattern

    assert station_code(35997) == "LGT-35997"
    assert station_point("LGT-837") == 837
    for code in ("LGT-0", "LGT-0837", "LGT-1234567", "LHMT-837", "837", "LGT-x"):
        assert station_point(code) is None
        assert not re.fullmatch(pattern, code)
    assert re.fullmatch(pattern, "LGT-35997")


def test_the_export_is_the_models_csv_on_the_portals_api():
    assert EXPORT_URL == (
        "https://get.data.gov.lt/datasets/gov/lgt/valstybinio_pozeminio_vlm_duomenys/"
        "PozeminioVandensLygis/:format/csv"
    )


def test_a_stored_export_is_the_same_bytes_gzip_compressed():
    stored = packed(fixture())

    assert stored == packed(fixture())
    assert gzip.decompress(stored) == plain(stored) == fixture()
    assert read_export(stored, filename="x") == read_export(fixture(), filename="x")
    with pytest.raises(ObserwatorDataError) as caught:
        read_export(stored[:40], filename="stored.csv.gz")
    assert caught.value.details["file"] == "stored.csv.gz"


def test_lks94_positions_are_converted_to_wgs84():
    # The values of PROJ 9 (pyproj 3.8, EPSG:3346 to EPSG:4326) for two points of the
    # export: Juodkrantė on the Curonian Spit, Semeliškės east of Kaunas.
    assert lks94_to_wgs84(6159959, 318249) == (55.540675, 21.120026)
    assert lks94_to_wgs84(6059363, 542072) == (54.668968, 24.652213)


def test_each_point_is_read_once_with_its_post_borehole_and_position():
    export = read_export(fixture(), filename=EXPORT)

    assert [point.point for point in export.points] == [837, 35965, 35997]
    margiai, ukmerge, semeliskes = export.points
    assert (margiai.post, margiai.post_id, margiai.borehole) == ("Margiai", 97, None)
    assert (margiai.northing, margiai.easting, margiai.elevation) == (
        5989145.0,
        545121.0,
        126.36,
    )
    assert (margiai.latitude, margiai.longitude) == (54.037801, 24.688841)
    assert (ukmerge.post, ukmerge.borehole) == ("Ukmergės MS", 35965)
    assert (semeliskes.post, semeliskes.elevation) == ("Semeliškių VMS", 108.0)


def test_a_day_given_more_than_once_with_the_same_values_is_one_reading():
    export = read_export(fixture(), filename=EXPORT)

    assert [
        (item.day, item.depth_cm, item.level, item.temperature)
        for item in export.readings[837]
    ] == [
        (date(2020, 1, 3), 1127, 115.09, 7.8),
        (date(2020, 1, 5), 1128, 115.08, 7.8),
        (date(2020, 1, 6), 1125, 115.11, 7.8),
    ]
    # Oldest first whatever the export's order; water above the ground is negative.
    assert [(item.day.day, item.depth_cm) for item in export.readings[35997]] == [
        (19, -15),
        (20, 12),
        (21, -9),
        (22, -8),
    ]
    assert [item.day for item in export.readings[35965]] == [
        date(2026, 4, 14),
        date(2026, 4, 17),
    ]


def test_empty_values_are_no_reading_of_their_quantity():
    content = changed(",2020-01-03,1127,115.09,7.8", ",2020-01-03,,,", 2)

    reading = read_export(content, filename=EXPORT).readings[837][0]

    assert (reading.depth_cm, reading.level, reading.temperature) == (None, None, None)


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"", "lygis_cm"),
        (changed("lygis_cm", "lygis"), "lygis_cm"),
        (changed(",2020-01-03,", ",2020-01-32,"), "2020-01-32"),
        (changed(",1127,", ",11.27,"), "11.27"),
        (changed(",115.09,", ",1e2,"), "1e2"),
        (changed(",837,POINT", ",0837,POINT"), "0837"),
        (changed("POINT (5989145 545121)", "POINT (545121)"), "POINT (545121)"),
        (changed(",Margiai,", ",,"), '""'),
        (changed(",7.8\r\n", ",7.8,1\r\n"), "number of fields"),
    ],
)
def test_bytes_of_no_export_are_refused_naming_the_place(content, problem):
    with pytest.raises(ObserwatorDataError) as caught:
        read_export(content, filename=EXPORT)

    assert problem in str(caught.value)
    assert caught.value.details["file"] == EXPORT


def test_a_header_alone_gives_no_measurement():
    header = fixture().split(b"\r\n", 1)[0] + b"\r\n"

    with pytest.raises(ObserwatorDataError, match="no measurement"):
        read_export(header, filename=EXPORT)


@pytest.mark.parametrize(
    ("old", "new", "column"),
    [
        (",97,837,", ",98,837,", "posto_id"),
        ("POINT (5989145 545121),,", "POINT (5989145 545122),,", "koord"),
        (",,126.36,", ",,126.37,", "abs_aukstis"),
    ],
)
def test_a_point_whose_rows_disagree_is_refused(old, new, column):
    # The second row of Margiai changed.
    text = fixture().decode()
    first = text.index(old) + len(old)
    content = (text[:first] + text[first:].replace(old, new, 1)).encode()

    with pytest.raises(ObserwatorDataError) as caught:
        read_export(content, filename=EXPORT)

    assert f"point 837 has another {column}" in str(caught.value)


def test_a_day_given_twice_with_other_values_is_refused():
    # The second 2020-01-03 of Margiai one centimetre lower.
    text = fixture().decode()
    old = ",2020-01-03,1127,115.09,7.8"
    second = text.index(old, text.index(old) + 1)
    content = text[:second] + ",2020-01-03,1128,115.08,7.8" + text[second + len(old) :]

    with pytest.raises(ObserwatorDataError, match="2020-01-03 twice"):
        read_export(content.encode(), filename=EXPORT)


def test_the_public_parser_gives_each_point_as_a_groundwater_bore():
    stations = parse_lgt_stations(packed(fixture()))

    assert [
        (item.station_code, item.name, item.latitude, item.longitude)
        for item in stations
    ] == [
        ("LGT-837", "Margiai", 54.037801, 24.688841),
        ("LGT-35965", "Ukmergės MS", 55.26419, 24.760735),
        ("LGT-35997", "Semeliškių VMS", 54.668968, 24.652213),
    ]
    assert {(item.kind, item.groundwater_kind, item.provider) for item in stations} == {
        ("groundwater", "bore", "LGT")
    }
    assert {item.river for item in stations} == {None}


def test_each_day_is_a_record_of_the_depth_in_metres_the_level_and_the_temperature():
    export = read_export(
        changed(",2022-02-20,12,107.88,8.0", ",2022-02-20,12,107.88,"), filename=EXPORT
    )
    codes = source_codes("LGT", LEVELS)

    assert dict(codes) == {
        "temperatura": "T",
        "lygis_abs": "H_asl",
        "lygis_cm": "depth_to_water",
    }
    records = list(daily_records(export, dataset=LEVELS, codes=codes))

    assert [(item.station_code, item.date) for item in records][:4] == [
        ("LGT-837", date(2020, 1, 3)),
        ("LGT-837", date(2020, 1, 5)),
        ("LGT-837", date(2020, 1, 6)),
        ("LGT-35965", date(2026, 4, 14)),
    ]
    assert len(records) == 9
    above, dry = records[5], records[6]
    assert (above.date, above.dataset, above.hydro_year) == (
        date(2022, 2, 19),
        LEVELS,
        2022,
    )
    assert {
        name: (item.value, item.flag) for name, item in above.measurements.items()
    } == {
        "depth_to_water": (-0.15, "value"),
        "H_asl": (108.15, "value"),
        "T": (8.0, "value"),
    }
    assert dry.measurements["depth_to_water"].value == 0.12
    assert (dry.measurements["T"].value, dry.measurements["T"].flag) == (
        None,
        "missing",
    )
    # LGT gives no flags: no source_flag.
    assert {item.measurements["H_asl"].source_flag for item in records} == {None}
    # A day of November or December belongs to the next hydrological year.
    late = read_export(changed(",2020-01-03,", ",2019-11-30,", 2), filename=EXPORT)
    first = next(daily_records(late, dataset=LEVELS, codes=codes))
    assert (first.date, first.hydro_year) == (date(2019, 11, 30), 2020)
