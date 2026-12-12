"""
KNMI's parsers (`obserwator._parsing.knmi`, ADR-052) on answers recorded on 2026-12-12.

``daggegevens.html``: the page of the daily data with three of its 52 station rows
(209 IJmond, 260 De Bilt, 265 Soesterberg, closed in 2008). ``uurgegevens.html``: the
page of the hourly data with the links of stations 260 and 265 only, and its broken
link ``uurgeg_251_-.zip`` as published. ``positions.txt``: the answer of the scripted
route to one day (1901-01-01) of ``TG`` of every station, whose header lists 51
stations. ``etmgeg_265.zip`` and ``uurgeg_265_2001-2010.zip``: KNMI's files of station
265 cut to their header and eight rows, the member's time kept.
"""

import io
import re
import zipfile
from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing.knmi import (
    DAILY_DIR,
    HOURLY_DIR,
    file_name,
    listed_names,
    read_positions,
    read_stations,
    read_zip,
    station_code,
    station_of,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_knmi_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "knmi"


def fixture(name):
    """A recorded answer as it came."""
    return (FIXTURES / name).read_bytes()


def zipped(name, text, *, when=(2026, 12, 11, 14, 39, 0)):
    """A ZIP of one member ``text`` named ``name`` and dated ``when``."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo(name, date_time=when), text)
    return buffer.getvalue()


def member(name):
    """The text of a recorded ZIP fixture."""
    with zipfile.ZipFile(io.BytesIO(fixture(name))) as archive:
        return archive.read(archive.namelist()[0])


def test_a_code_is_the_station_number():
    pattern = re.compile(get_provider("KNMI").station_code_pattern)

    assert (station_code(260), station_code("209")) == ("KNMI-260", "KNMI-209")
    assert station_of("KNMI-260") == "260"
    assert pattern.fullmatch("KNMI-260")
    assert [station_of(code) for code in ("KNMI-26", "KNMI-2600", "DMI-260")] == [
        None,
        None,
        None,
    ]


def test_the_names_of_the_files_give_their_station_and_decade():
    assert file_name("etmgeg_260.zip", hourly=False).stn == "260"
    hourly = file_name("uurgeg_260_2021-2030.zip", hourly=True)
    assert (hourly.stn, hourly.first, hourly.last) == ("260", 2021, 2030)
    # The page's broken link and a span of another length are no files.
    assert file_name("uurgeg_251_-.zip", hourly=True) is None
    assert file_name("uurgeg_260_2021-2040.zip", hourly=True) is None
    assert file_name("etmgeg_260.zip", hourly=True) is None


def test_the_page_names_every_station_with_its_days():
    stations = read_stations(fixture("daggegevens.html"), filename="p")

    assert [(item.stn, item.name) for item in stations] == [
        ("209", "IJmond"),
        ("260", "De Bilt"),
        ("265", "Soesterberg"),
    ]
    bilt = stations[1]
    assert (bilt.first, bilt.last) == (date(1901, 1, 1), date(2026, 12, 10))
    assert [
        entry.station_code for entry in parse_knmi_stations(fixture("daggegevens.html"))
    ] == [
        "KNMI-209",
        "KNMI-260",
        "KNMI-265",
    ]


def test_a_page_linking_a_daily_file_no_row_reads_is_refused():
    # A row whose form changed would leave its station out silently.
    page = fixture("daggegevens.html").decode()
    changed = page.replace('<td class="">260</td>', '<td class="">260 </td>x', 1)

    with pytest.raises(ObserwatorDataError, match="etmgeg_260.zip"):
        read_stations(changed.encode(), filename="p")


def test_the_pages_link_the_files_of_their_directory():
    daily = listed_names(fixture("daggegevens.html"), directory=DAILY_DIR, filename="p")
    hourly = listed_names(
        fixture("uurgegevens.html"), directory=HOURLY_DIR, filename="p"
    )

    assert daily == {"etmgeg_209.zip", "etmgeg_260.zip", "etmgeg_265.zip"}
    assert len(hourly) == 14 and "uurgeg_260_2021-2030.zip" in hourly
    # The all-station files (jaar.zip) and the broken link are no station files.
    assert not any(name.startswith(("jaar", "uurgeg_251")) for name in hourly)
    with pytest.raises(ObserwatorDataError):
        listed_names(b"<html></html>", directory=DAILY_DIR, filename="p")


def test_the_scripted_routes_header_gives_the_positions():
    positions = {
        item.stn: item
        for item in read_positions(fixture("positions.txt"), filename="s")
    }

    assert len(positions) == 51
    bilt = positions["260"]
    assert (bilt.longitude, bilt.latitude, bilt.altitude_m) == (5.18, 52.1, 1.9)
    with pytest.raises(ObserwatorDataError):
        read_positions(b"# STN,YYYYMMDD,   TG\n  260,19010101,  -50\n", filename="s")


def test_a_station_file_is_a_whole_zip_of_its_station():
    daily = fixture("etmgeg_265.zip")
    hourly = fixture("uurgeg_265_2001-2010.zip")

    assert read_zip(daily, name="etmgeg_265.zip", filename="d") == len(
        member("etmgeg_265.zip")
    )
    assert read_zip(hourly, name="uurgeg_265_2001-2010.zip", filename="h") > 0
    # Cut, of another member, of another station, or without KNMI's source line.
    with pytest.raises(ObserwatorDataError):
        read_zip(daily[: len(daily) // 2], name="etmgeg_265.zip", filename="d")
    with pytest.raises(ObserwatorDataError, match="other.txt"):
        read_zip(
            zipped("other.txt", member("etmgeg_265.zip")),
            name="etmgeg_265.zip",
            filename="d",
        )
    with pytest.raises(ObserwatorDataError, match="260"):
        read_zip(
            zipped("etmgeg_260.txt", member("etmgeg_265.zip")),
            name="etmgeg_260.zip",
            filename="d",
        )
    with pytest.raises(ObserwatorDataError):
        read_zip(
            zipped("etmgeg_265.txt", b"265,20010101\n"),
            name="etmgeg_265.zip",
            filename="d",
        )
