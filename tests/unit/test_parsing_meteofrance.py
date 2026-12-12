"""
Météo-France's parsers (`obserwator._parsing.meteofrance`, ADR-052) on answers recorded
on 2026-12-12.

``POSTES_MF.csv``: five of the 14,751 stations of the list (Ambérieu, closed in 1886;
Arbent; Ajaccio airport and Rennes-Saint-Jacques, synoptic; Les Abymes overseas, closed).
``listing-quot-1.xml`` and ``listing-quot-2.xml``: the files of département 35 and the
two field descriptions of the folder ``BASE/QUOT``, cut into two pages of S3's listing
(four keys a page, the first page's ``NextContinuationToken`` ``next-35``).
``Q_35_avant-1949_autres-parametres.csv.gz``: that file cut to its header and five rows,
gzip-compressed again with its header's time.
"""

import gzip
import re
from datetime import date
from pathlib import Path

import pytest

from obserwator._parsing.meteofrance import (
    departement,
    file_name,
    listing_url,
    parse_listing,
    read_csv_gz,
    read_stations,
    station_code,
    station_of,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_meteofrance_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "meteofrance"
QUOT = "Q_35_avant-1949_autres-parametres.csv.gz"


def fixture(name):
    """A recorded answer as it came."""
    return (FIXTURES / name).read_bytes()


def test_a_code_is_the_station_number_of_eight_digits():
    pattern = re.compile(get_provider("METEOFRANCE").station_code_pattern)

    assert station_code("1014002") == "METEOFRANCE-01014002"
    assert station_of("METEOFRANCE-01014002") == "01014002"
    assert pattern.fullmatch("METEOFRANCE-97101001")
    assert station_of("METEOFRANCE-1014002") is None
    # The files are named by the département: of three digits overseas.
    assert [departement(n) for n in ("01014002", "20004002", "97101001")] == [
        "01",
        "20",
        "971",
    ]


def test_the_names_of_the_files_give_their_departement_and_period():
    daily = file_name(
        "Q_35_previous-1950-2024_RR-T-Vent.csv.gz", folder="QUOT", first_year=1786
    )
    before = file_name(
        "Q_35_avant-1949_autres-parametres.csv.gz", folder="QUOT", first_year=1786
    )
    hourly = file_name("H_971_1770-1779.csv.gz", folder="HOR", first_year=1770)

    assert (daily.departement, daily.first, daily.last, daily.group) == (
        "35",
        1950,
        2024,
        "RR-T-Vent",
    )
    assert (before.first, before.last) == (1786, 1949)
    assert (hourly.departement, hourly.first, hourly.last) == ("971", 1770, 1779)
    # A daily name without its group, a file of another folder, the descriptions.
    assert (
        file_name("Q_35_latest-2025-2026.csv.gz", folder="QUOT", first_year=1786)
        is None
    )
    assert file_name("MN_35_2010-2019.csv.gz", folder="HOR", first_year=1770) is None
    assert (
        file_name("Q_descriptif_champs_RR-T-Vent.csv", folder="QUOT", first_year=1786)
        is None
    )


def test_the_listing_is_read_page_by_page():
    first, token = parse_listing(fixture("listing-quot-1.xml"), url="u")
    second, last = parse_listing(fixture("listing-quot-2.xml"), url="u")

    assert (len(first), token, len(second), last) == (4, "next-35", 4, None)
    assert first[0].name == "Q_35_avant-1949_RR-T-Vent.csv.gz"
    assert (first[0].size, first[0].etag) == (
        2307530,
        '"d527f864813527661a87bf1f672b8d75"',
    )
    assert second[0].etag.endswith('-2"')
    assert listing_url(
        "meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/QUOT", "t"
    ) == (
        "https://meteofrance.s3.sbg.io.cloud.ovh.net/?list-type=2"
        "&prefix=data%2Fsynchro_ftp%2FBASE%2FQUOT%2F&continuation-token=t"
    )


def test_a_cut_listing_without_its_next_page_is_refused():
    page = fixture("listing-quot-1.xml").replace(
        b"<NextContinuationToken>next-35</NextContinuationToken>", b""
    )

    with pytest.raises(ObserwatorDataError, match="cut"):
        parse_listing(page, url="u")
    with pytest.raises(ObserwatorDataError):
        parse_listing(b"<Error><Code>AccessDenied</Code></Error>", url="u")


def test_the_list_gives_every_station_with_its_days_and_position():
    stations = {
        item.number: item
        for item in read_stations(fixture("POSTES_MF.csv"), filename="p")
    }

    assert list(stations) == [
        "01004003",
        "01014002",
        "20004002",
        "35281001",
        "97101001",
    ]
    rennes = stations["35281001"]
    assert (rennes.type, rennes.closed, rennes.running) == (0, None, True)
    assert rennes.latitude == pytest.approx(48.068833)
    abymes = stations["97101001"]
    assert (abymes.closed, abymes.utc_offset) == (date(2023, 12, 31), -4)
    entries = parse_meteofrance_stations(fixture("POSTES_MF.csv"))
    assert entries[0].station_code == "METEOFRANCE-01004003"


def test_a_cut_or_malformed_list_is_refused():
    content = fixture("POSTES_MF.csv")

    with pytest.raises(ObserwatorDataError, match="cut"):
        read_stations(content[:-20], filename="p")
    with pytest.raises(ObserwatorDataError):
        read_stations(content.replace(b"NOM_USUEL", b"NOM"), filename="p")
    with pytest.raises(ObserwatorDataError):
        read_stations(content + content.splitlines(keepends=True)[1], filename="p")


def test_a_file_of_values_is_a_whole_gzip_of_its_csv():
    content = fixture(QUOT)
    text = gzip.decompress(content)

    assert read_csv_gz(content, filename="q") == len(text)
    with pytest.raises(ObserwatorDataError):
        read_csv_gz(content[:-12], filename="q")
    with pytest.raises(ObserwatorDataError, match="NUM_POSTE"):
        read_csv_gz(gzip.compress(text[10:]), filename="q")
    with pytest.raises(ObserwatorDataError, match="cut"):
        read_csv_gz(gzip.compress(text[:-1]), filename="q")
