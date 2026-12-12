"""
Hub'Eau's parsers (`obserwator._parsing.hubeau`, ADR-054) on answers recorded on 2026-12-12.

``hydro-stations.json``: four stations cut from the list of ``Hydrométrie`` (6,574
stations, count and links kept): a station of Guadeloupe, the Rhine at Basel (in
service, opened on 1899-12-31), the Neuergraben at Boofzheim (2005 to 2015) and the Orb
at Bédarieux (in service since 1980). ``elab-*``: a station's year of elaborated values
(the Orb's 2024, 1,512 values, two of them validated; the Neuergraben's 2013, 1,508
pre-validated). ``changes-Y251002001-A052034001.json``: the change scan of two stations
from 2026-11-01 (291 values of the Orb's 2026). ``refused-grandeur.json``: Hub'Eau's
refusal of two quantities in one query. ``groundwater-*``: boreholes cut from both
answers of the borehole list of ``Piézométrie`` (7,998 and 15,414 boreholes): Béon
(unnamed, 2014 to 2016), Auzances (from 2007) and Carrebous (2010 to 2020); Flaucourt
and Saint-Pierre of Réunion. ``chronicle-*``: a borehole's year of levels
(Saint-Pierre's 2024, 364 values controlled to the second level; Flaucourt's 2026 to 10
December, raw and controlled; Carrebous' 2020, 8 values).
"""

import gzip
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from obserwator._parsing.hubeau import (
    CONTROLLED,
    DEPARTMENTS,
    PAGE_LIMIT,
    changes_url,
    chronicle_url,
    elab_url,
    groundwater_stations_url,
    hydro_stations_url,
    packed,
    read_changes,
    read_chronicle,
    read_elab,
    read_groundwater_stations,
    read_hydro_stations,
    read_refusal,
    station_code,
    station_of,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import (
    parse_hubeau_groundwater_stations,
    parse_hubeau_stations,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hubeau"


def fixture(name):
    """A recorded answer as it came (a ``.gz`` fixture unpacked)."""
    data = (FIXTURES / name).read_bytes()
    return gzip.decompress(data) if name.endswith(".gz") else data


def answer(records, **fields):
    """A Hub'Eau answer of one page holding ``records``."""
    document = {
        "count": len(records),
        "first": "https://hubeau.eaufrance.fr/…",
        "prev": None,
        "next": None,
        "api_version": "2.0.1",
        "data": records,
        **fields,
    }
    return json.dumps(document).encode()


def test_a_code_is_the_station_code_of_hubeau():
    pattern = re.compile(get_provider("HUBEAU").station_code_pattern)

    assert station_code("Y251002001") == "HUBEAU-Y251002001"
    assert station_of("HUBEAU-Y251002001") == ("hydro", "Y251002001")
    assert station_of("HUBEAU-BSS002PJXA") == ("groundwater", "BSS002PJXA")
    assert pattern.fullmatch("HUBEAU-1011000101")
    assert pattern.fullmatch("HUBEAU-BSS002PJXA")
    assert [
        station_of(code)
        for code in (
            "HUBEAU-Y2510020",
            "HUBEAU-Y2510020AB",
            "HUBEAU-BSS02PJXA",
            "HUBEAU-BSS002PJX1",
            "DMI-M06180",
        )
    ] == [None] * 5


def test_the_list_gives_every_station_closed_ones_too():
    stations = {
        item.code: item
        for item in read_hydro_stations(
            fixture("hydro-stations.json"), filename="stations.json"
        )
    }

    assert list(stations) == ["1011000101", "A021005050", "A052034001", "Y251002001"]
    orb = stations["Y251002001"]
    assert (orb.name, orb.river, orb.in_service) == ("L'Orb à Bédarieux", "L'Orb", True)
    assert (orb.opened.isoformat(), orb.closed) == ("1980-01-01", None)
    closed = stations["A052034001"]
    assert (closed.in_service, closed.closed.isoformat()) == (False, "2015-06-22")
    entries = parse_hubeau_stations(
        packed(fixture("hydro-stations.json")), filename="stations.json.gz"
    )
    assert [(item.kind, item.provider) for item in entries] == [("hydro", "HUBEAU")] * 4
    assert entries[3].station_code == "HUBEAU-Y251002001"


def test_a_list_of_more_stations_than_it_holds_may_be_cut_and_is_refused():
    document = json.loads(fixture("hydro-stations.json"))
    following = {**document, "next": hydro_stations_url() + "&page=2"}
    fewer = {**document, "count": document["count"] + 1}

    for content in (following, fewer):
        with pytest.raises(ObserwatorDataError, match="may be cut"):
            read_hydro_stations(json.dumps(content).encode(), filename="list")
    with pytest.raises(ObserwatorDataError, match="no station"):
        read_hydro_stations(answer([]), filename="list")


def test_a_year_records_its_statuses_and_its_latest_integration():
    elab = read_elab(
        fixture("elab-Y251002001-2024.json.gz"),
        code="Y251002001",
        year=2024,
        filename="2024.json",
    )

    assert (elab.records, elab.statuses, elab.validated) == (1512, (4, 12, 16), False)
    latest = max(
        datetime.fromisoformat(row["date_prod"])
        for row in json.loads(fixture("elab-Y251002001-2024.json.gz"))["data"]
    )
    assert elab.produced == latest.astimezone(UTC)
    assert elab.produced_count >= 1
    empty = read_elab(answer([]), code="Y251002001", year=1950, filename="1950")
    assert (empty.records, empty.statuses, empty.produced) == (0, (), None)
    # A day without a result has no status either (K118001010's July 2025 QINM).
    document = json.loads(fixture("elab-Y251002001-2024.json.gz"))
    document["data"][0].update(resultat_obs_elab=None, code_statut=None)
    gap = read_elab(
        json.dumps(document).encode(), code="Y251002001", year=2024, filename="2024"
    )
    assert (gap.statuses, gap.validated) == ((None, 4, 12, 16), False)


def test_an_answer_of_another_station_or_year_or_a_cut_one_is_refused():
    content = fixture("elab-A052034001-2013.json.gz")
    full = json.loads(content)
    cut = {**full, "count": full["count"] + 5}

    with pytest.raises(ObserwatorDataError, match="not of Y251002001"):
        read_elab(content, code="Y251002001", year=2013, filename="2013")
    with pytest.raises(ObserwatorDataError, match="outside the year 2014"):
        read_elab(content, code="A052034001", year=2014, filename="2014")
    with pytest.raises(ObserwatorDataError, match="may be cut"):
        read_elab(json.dumps(cut).encode(), code="A052034001", year=2013, filename="x")


def test_a_year_and_a_scan_ask_one_page_of_hubeaus_largest():
    year = parse_qs(urlsplit(elab_url("Y251002001", 2024)).query)
    scan = parse_qs(
        urlsplit(
            changes_url(
                ["Y251002001", "A052034001"],
                datetime(2026, 11, 1, 1, 30, tzinfo=UTC),
            )
        ).query
    )

    assert year == {
        "code_entite": ["Y251002001"],
        "date_debut_obs_elab": ["2024-01-01"],
        "date_fin_obs_elab": ["2024-12-31"],
        "size": [str(PAGE_LIMIT)],
    }
    assert scan == {
        "code_entite": ["Y251002001,A052034001"],
        "date_debut_prod": ["2026-11-01T01:30:00Z"],
        "fields": ["code_station,date_obs_elab,date_prod"],
        "size": [str(PAGE_LIMIT)],
    }


def test_a_scan_page_gives_each_values_station_year_and_time_of_integration():
    page = read_changes(fixture("changes-Y251002001-A052034001.json"), filename="scan")

    assert (page.count, len(page.values), page.next) == (291, 291, None)
    assert {(code, year) for code, year, _ in page.values} == {("Y251002001", 2026)}
    assert all(
        moment >= datetime(2026, 11, 1, tzinfo=UTC) for *_, moment in page.values
    )
    following = json.loads(fixture("changes-Y251002001-A052034001.json"))
    following["next"] = "https://hubeau.eaufrance.fr/api/v2/hydrometrie/obs_elab?c=2"
    assert (
        read_changes(json.dumps(following).encode(), filename="scan").next
        == (following["next"])
    )


def test_a_refusal_gives_hubeaus_message_and_its_fields():
    text = read_refusal(fixture("refused-grandeur.json"))

    assert text.startswith("Invalid sites request; grandeur_hydro_elab: ")
    assert read_refusal(b"<html>") is None


# --------------------------------------------------------------------------
# Piézométrie
# --------------------------------------------------------------------------


def test_the_borehole_list_is_two_answers_of_every_departement_once():
    groups = list(DEPARTMENTS.values())
    every = [code for group in groups for code in group]
    first = parse_qs(urlsplit(groundwater_stations_url("01-49")).query)

    # Hub'Eau takes at most 100 départements a query and pages to 20,000 boreholes.
    assert all(len(group) <= 100 for group in groups)
    assert len(every) == len(set(every))
    assert {"2A", "2B", "01", "95", "974"} <= set(every) and "20" not in every
    assert first["code_departement"] == [",".join(DEPARTMENTS["01-49"])]
    assert first["size"] == [str(PAGE_LIMIT)]


def test_a_borehole_list_gives_its_codes_dates_and_a_name():
    stations = {
        item.code: item
        for name in ("groundwater-01-49.json", "groundwater-50-976.json")
        for item in read_groundwater_stations(fixture(name), filename=name)
    }
    entries = parse_hubeau_groundwater_stations(
        packed(fixture("groundwater-50-976.json"))
    )

    pierre = stations["BSS002PJXA"]
    assert (pierre.code_bss, pierre.department) == ("12288X0089/PIEZO.", "974")
    assert (pierre.first.isoformat(), pierre.last.isoformat()) == (
        "1996-11-13",
        "2026-12-02",
    )
    # Without its own name, its commune and older code; ADES's -999 is no altitude.
    unnamed = stations["BSS001TULG"]
    assert unnamed.name == "Béon (07011X0117/RN00)"
    assert unnamed.altitude_m is None
    assert [(entry.kind, entry.station_code) for entry in entries] == [
        ("groundwater", "HUBEAU-BSS000ECSU"),
        ("groundwater", "HUBEAU-BSS002PJXA"),
    ]


def test_a_borehole_list_cut_or_without_a_bss_code_is_refused():
    document = json.loads(fixture("groundwater-01-49.json"))
    cut = {**document, "count": document["count"] + 1}
    other = {**document, "data": [{**document["data"][0], "bss_id": "07011X0117"}]}

    for wrong in (cut, other):
        with pytest.raises(ObserwatorDataError):
            read_groundwater_stations(json.dumps(wrong).encode(), filename="list")


def test_a_boreholes_year_is_asked_to_the_next_new_year_and_records_its_statuses():
    asked = parse_qs(urlsplit(chronicle_url("BSS002PJXA", 2024)).query)
    controlled = read_chronicle(
        fixture("chronicle-BSS002PJXA-2024.json.gz"),
        code="BSS002PJXA",
        year=2024,
        filename="x",
    )
    current = read_chronicle(
        fixture("chronicle-BSS000ECSU-2026.json.gz"),
        code="BSS000ECSU",
        year=2026,
        filename="x",
    )
    empty = read_chronicle(answer([]), code="BSS002PJXA", year=2023, filename="x")

    # date_fin_mesure ends at 0 h of its day: the year's 31 December is asked too.
    assert (asked["date_debut_mesure"], asked["date_fin_mesure"]) == (
        ["2024-01-01"],
        ["2025-01-01"],
    )
    assert (controlled.records, controlled.last.isoformat()) == (364, "2024-12-31")
    assert (controlled.statuses, controlled.controlled) == ((CONTROLLED,), True)
    assert current.statuses == (
        "Donnée brute",
        "Donnée contrôlée niveau 1",
        CONTROLLED,
    )
    assert (current.last.isoformat(), current.controlled) == ("2026-12-10", False)
    assert (empty.records, empty.statuses, empty.controlled) == (0, (), False)


def test_a_boreholes_year_takes_the_next_new_year_only_of_its_own_borehole():
    rows = json.loads(fixture("chronicle-BSS003JPXE-2020.json.gz"))["data"]

    def read(**changes):
        content = answer([{**rows[0], **changes}])
        return read_chronicle(content, code="BSS003JPXE", year=2020, filename="x")

    # A value stamped at 0 h on 1 January comes in the answer of the year before.
    assert read(date_mesure="2021-01-01").last.isoformat() == "2021-01-01"
    for wrong in ({"date_mesure": "2021-01-02"}, {"bss_id": "BSS002PJXA"}):
        with pytest.raises(ObserwatorDataError):
            read(**wrong)
