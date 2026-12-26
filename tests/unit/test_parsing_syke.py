"""
The parsers of Syke's hydrological OData API (`obserwator._parsing.syke`, ADR-048).

Fixtures in ``tests/fixtures/syke/`` are answers of Hydrologiarajapinta 1.2 recorded on
2026-12-08 (one request every 2 s): the tables of the sites filtered to six site
numbers (``Paikka``, ``Havainnointi``, ``VedenkTasoTieto``) or whole (``Tila``,
``Omistaja``, ``Suure``, ``Lippu``), the first page of ``VedenkTasoTieto`` cut to three
rows, and years of a water level, a discharge and a water temperature (the latter two
cut to a few rows).
"""

import gzip
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from obserwator._parsing.syke import (
    DayValue,
    parse_syke_stations,
    read_levels,
    read_names,
    read_periods,
    read_sites,
    read_year,
    station_code,
    station_nro,
    table_rows,
    tm35fin_to_wgs84,
    year_url,
)
from obserwator.exceptions import ObserwatorDataError
from obserwator.providers.fi.syke import _spooled

FIXTURES = Path(__file__).parent.parent / "fixtures" / "syke"
API = "https://rajapinnat.ymparisto.fi/api/Hydrologiarajapinta/1.2/odata"
RECEIVED = datetime(2026, 12, 8, 12, tzinfo=UTC)


def fixture(name):
    """The bytes of a recorded answer."""
    return (FIXTURES / name).read_bytes()


def container(*pages, table="Paikka", status=200):
    """The pages of a table as ``store sync`` keeps them (ADR-030 D3's container)."""
    return _spooled(
        (RECEIVED, f"{API}/{table}?page={index}", status, page)
        for index, page in enumerate(pages)
    )


def test_a_site_number_is_the_code_and_back():
    assert station_code("0100150") == "SYKE-0100150"
    assert station_nro("SYKE-G595301") == "G595301"
    for other in ("SYKE-", "SYKE-g1", "SMHI-H1", "SYKE-12345678901", None):
        assert station_nro(other) is None


def test_a_year_is_one_query_of_its_table_and_columns():
    assert year_url("W", 3314, 2005) == (
        f"{API}/Vedenkorkeus?$filter=Paikka_Id%20eq%203314%20and%20Aika%20ge%20"
        "datetime%272005-01-01T00%3A00%3A00%27%20and%20Aika%20lt%20datetime%27"
        "2006-01-01T00%3A00%3A00%27&$orderby=Aika&$select=Aika,Arvo,Lippu_id"
    )
    # The surface water temperature has no flag to ask (an answer 400 otherwise).
    assert year_url("T", 1717, 2025).endswith("&$select=Aika,Arvo")
    assert "/Virtaama?" in year_url("Q", 1426, 2026)


def test_etrs_tm35fin_is_converted_to_wgs84_within_a_decimetre():
    # Tornio's gauge (3314): pyproj gives 24.14981316, 65.85570235 for EPSG:3067.
    lon, lat = tm35fin_to_wgs84(7306779, 369945)
    assert abs(lon - 24.14981316) < 2e-6
    assert abs(lat - 65.85570235) < 1e-6


def test_the_sites_are_read_from_their_container_and_a_page_alike():
    page = fixture("Paikka.json")

    stored = read_sites(container(page), filename="Paikka.jsonl.gz")

    assert stored == read_sites(page, filename="Paikka")
    by_id = {site.paikka: site for site in stored}
    assert {site.nro for site in stored} == {
        "01802",
        "0404810",
        "1402210",
        "6702520",
        "7300100",
        "G595301",
    }
    tornio = by_id[3314]
    assert (tornio.quantity, tornio.nro, tornio.name, tornio.state_id) == (
        "W",
        "6702520",
        "Tornionjoki, Tornion kaupunki",
        1,
    )
    # Äänekoski's water level is an external operator's, its discharge the ELY's.
    assert (by_id[1951].owner_id, by_id[998].owner_id) == (2, 16)
    # A snow course of site 01802 is no quantity Obserwator takes.
    assert by_id[1].quantity is None


def test_the_stations_are_the_site_numbers_with_w_q_or_t():
    stations = parse_syke_stations(fixture("Paikka.json"))

    assert [(item.station_code, item.name) for item in stations] == [
        ("SYKE-0404810", "Höytiäinen"),
        ("SYKE-1402210", "Äänekoski, ala"),
        ("SYKE-6702520", "Tornionjoki, Tornion kaupunki"),
        ("SYKE-7300100", "Oulankajoki"),
        ("SYKE-G595301", "Hossan pohjavesilampi 1212lampiAM"),
    ]
    assert {item.kind for item in stations} == {"hydro"}
    assert {item.provider for item in stations} == {"SYKE"}
    tornio = stations[2]
    assert (tornio.longitude, tornio.latitude) == (24.149813, 65.855702)


def test_a_period_names_the_years_of_a_site():
    periods = read_periods(fixture("Havainnointi.json"), filename="Havainnointi")

    tornio = periods[3314]
    assert (tornio.first, tornio.last, tornio.checked) == (
        date(2005, 11, 17),
        date(2026, 12, 7),
        None,
    )
    assert tornio.years == range(2005, 2027)
    assert periods[1426].area_km2 == 1986.0
    assert periods[3314].area_km2 is None


def test_the_height_systems_give_each_corrections():
    levels = read_levels(fixture("VedenkTasoTieto.json"), filename="VedenkTasoTieto")

    assert dict(levels[3314]) == {"N2000": 41, "N60": 0}
    assert dict(levels[2569]) == {"N2000": 15801, "N60": 15768}


def test_the_names_of_owners_and_states():
    owners = read_names(fixture("Omistaja.json"), table="Omistaja", filename="O")
    states = read_names(fixture("Tila.json"), table="Tila", filename="T")

    assert owners[2] == "Ulkopuolinen"
    assert owners[16] == "Ympäristöhallinto"
    assert dict(states) == {
        1: "Jatkuva",
        2: "Lopetettu",
        3: "Satunnainen",
        4: "Ei poiminnassa",
        5: "Määräaikainen",
    }


def test_a_page_of_another_table_is_refused():
    with pytest.raises(ObserwatorDataError) as caught:
        table_rows(fixture("Tila.json"), table="Omistaja", filename="Omistaja")

    assert caught.value.details == {"file": "Omistaja"}


def test_a_stored_answer_that_is_no_200_is_refused():
    data = container(b"<html>404</html>", status=404)

    with pytest.raises(ObserwatorDataError):
        table_rows(data, table="Paikka", filename="Paikka.jsonl.gz")


@pytest.mark.parametrize(
    ("name", "quantity", "year", "first", "last"),
    [
        (
            "Vedenkorkeus-3314-2005.json",
            "W",
            2005,
            DayValue(date(2005, 11, 17), 89.0, None),
            DayValue(date(2005, 12, 31), 130.0, None),
        ),
        (
            "Virtaama-1426-2026.json",
            "Q",
            2026,
            DayValue(date(2026, 1, 1), 11.84, 3),
            DayValue(date(2026, 12, 7), 18.94, 108),
        ),
        (
            "LampoPintavesi-1717-2025.json",
            "T",
            2025,
            DayValue(date(2025, 5, 31), 9.8, None),
            DayValue(date(2025, 11, 12), 1.5, None),
        ),
    ],
    ids=["level", "discharge", "temperature"],
)
def test_a_year_gives_its_days_as_published(name, quantity, year, first, last):
    data = fixture(name)

    values = read_year(data, quantity=quantity, year=year, filename=name)

    assert (values[0], values[-1]) == (first, last)
    # Stored gzip-compressed, read alike.
    assert values == read_year(
        gzip.compress(data), quantity=quantity, year=year, filename=name
    )


def test_a_flag_that_is_no_number_is_a_data_error():
    """Read as no flag, a value of the model would pass for an observation."""
    page = json.loads(fixture("Vedenkorkeus-3314-2005.json"))
    page["value"][0]["Lippu_id"] = "seven"

    with pytest.raises(ObserwatorDataError, match="seven"):
        read_year(json.dumps(page).encode(), quantity="W", year=2005, filename="x")


def test_a_year_without_values_is_empty():
    assert (
        read_year(
            fixture("Vedenkorkeus-3314-1990.json"),
            quantity="W",
            year=1990,
            filename="x",
        )
        == ()
    )


@pytest.mark.parametrize(
    ("quantity", "year"),
    [("Q", 2005), ("W", 2006)],
    ids=["other-table", "other-year"],
)
def test_a_year_of_another_table_or_year_is_refused(quantity, year):
    with pytest.raises(ObserwatorDataError):
        read_year(
            fixture("Vedenkorkeus-3314-2005.json"),
            quantity=quantity,
            year=year,
            filename="x",
        )


def test_a_value_that_is_no_number_is_refused_and_not_read_as_missing():
    data = fixture("Vedenkorkeus-3314-2005.json")
    changed = re.sub(rb'"Arvo":\s*"?[-0-9.]+"?', b'"Arvo":"12,5"', data, count=1)
    assert changed != data
    with pytest.raises(ObserwatorDataError, match="12,5"):
        read_year(changed, quantity="W", year=2005, filename="x")


def test_a_year_with_a_next_page_is_refused():
    paged = fixture("Vedenkorkeus-3314-1990.json").replace(
        b'"value":[', b'"odata.nextLink":"https://example.org/next","value":['
    )

    with pytest.raises(ObserwatorDataError):
        read_year(paged, quantity="W", year=1990, filename="x")
