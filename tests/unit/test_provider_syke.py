"""
The adapter of Syke on its own (`obserwator.providers.fi.syke`, ADR-048).

Its files named by their server paths, the station list asked live (served by respx:
any request no route answers fails the test) and a download's check of its answers.
The catalog ``fi.syke.stations`` is built offline from tables written into a raw root
as ``store sync`` stores them (each the container of its pages): the answers recorded
on 2026-12-08 for six site numbers (`tests.unit.test_parsing_syke`).
"""

import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.syke import API, packed, year_url
from obserwator.datasets import _archive_from_path, archive_files, get_dataset
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorValidationError,
)
from obserwator.fetch import DownloadResult
from obserwator.providers.fi import syke as adapter
from obserwator.providers.fi.syke import ADAPTER
from obserwator.store import build_catalog, init_store, write_archive
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_syke import container, fixture

SITES = get_dataset("fi.syke.sites")
LEVEL = get_dataset("fi.syke.level_daily")
DISCHARGE = get_dataset("fi.syke.discharge_daily")
TEMPERATURE = get_dataset("fi.syke.temperature_daily")
HOST_API = API.removeprefix("https://")


@pytest.fixture(autouse=True)
def configuration(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` of the test's own; a pacer and a clock of the test's."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setattr(
        fetch, "_clock", lambda: FakeClock(datetime(2026, 12, 8, 12, tzinfo=UTC))
    )
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())


def store_tables(raw, tables=None):
    """Each table of the catalog's sources, stored as ``store sync`` stores it."""
    for _, archive in ADAPTER.catalog_sources(raw):
        assert archive is not None
        table = archive.url.rsplit("/", 1)[1]
        pages = (tables or {}).get(table) or (fixture(f"{table}.json"),)
        data = container(*pages, table=table)
        response = DownloadResult(data, archive.url, None, None, len(data))
        write_archive(raw, archive=archive, response=response)


def catalog(tmp_path, tables=None):
    """The features of the catalog built from the stored tables, by id."""
    raw = init_store(tmp_path / "raw").root
    store_tables(raw, tables)
    data = tmp_path / "data"
    build_catalog(data, raw_root=raw, provider="SYKE")
    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    return document, data


# --------------------------------------------------------------------------
# The catalog
# --------------------------------------------------------------------------


def test_every_site_number_has_its_operator_in_owner_and_follows_both_schemas(
    tmp_path,
):
    document, data = catalog(tmp_path)
    features = {
        feature["id"]: feature["properties"] for feature in document["features"]
    }

    # The snow course and evaporation of 01802 make no station (ADR-048 D12).
    assert {code: properties["owner"] for code, properties in features.items()} == {
        "SYKE-0404810": "Ulkopuolinen",
        "SYKE-1402210": "Ulkopuolinen",
        "SYKE-6702520": "Ympäristöhallinto",
        "SYKE-7300100": "Ympäristöhallinto",
        "SYKE-G595301": "Ympäristöhallinto",
    }
    tornio = features["SYKE-6702520"]
    assert tornio["location_source"] == "fi.syke.sites"
    assert tornio["border_check"] == "unchecked"
    assert (tornio["gauge_zero_m"], tornio["gauge_zero_datum"]) == (0.41, "N2000")
    assert tornio["syke"]["height_systems"] == {"N2000": 41, "N60": 0}
    (tornio_feature,) = (f for f in document["features"] if f["id"] == "SYKE-6702520")
    assert tornio_feature["geometry"]["coordinates"] == [24.149813, 65.855702]
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert {
        feature["id"]: feature["properties"]["owner"]
        for feature in exported["features"]
    } == {code: properties["owner"] for code, properties in features.items()}
    assert schema_errors(exported, "obserwator-stations-export-1") == []


def test_a_station_is_its_quantities_placed_by_its_water_level(tmp_path):
    document, _ = catalog(tmp_path)
    features = {feature["id"]: feature for feature in document["features"]}

    aanekoski = features["SYKE-1402210"]
    properties = aanekoski["properties"]
    # Placed and named by its water level (1951), though its discharge (998) and
    # temperature (1670) lie elsewhere; running while its water level is.
    assert properties["name"] == "Äänekoski, ala"
    assert aanekoski["geometry"]["coordinates"] == [25.734466, 62.598162]
    assert properties["active"] is True
    assert properties["syke"]["sites"] == {"W": 1951, "Q": 998, "T": 1670}
    assert properties["syke"]["quantities"] == "W Q T"
    assert properties["syke"]["running_quantities"] == "W"
    # The discharge's catchment; the first and last days of any of its quantities.
    assert properties["catchment_area_km2"] == 9598.0
    assert (properties["syke"]["first"], properties["syke"]["last"]) == (
        "1900-01-01",
        "2026-11-30",
    )
    assert properties["established_year"] == 1900
    # A closed site stays in the catalog.
    assert features["SYKE-0404810"]["properties"]["active"] is False


@pytest.mark.parametrize(
    ("state", "active"),
    [
        (3, True),  # Satunnainen: occasional
        (5, True),  # Määräaikainen: fixed-term
        (4, False),  # Ei poiminnassa: not collected
    ],
)
def test_an_occasional_or_fixed_term_site_is_active(tmp_path, state, active):
    rows = json.loads(fixture("Paikka.json"))
    for row in rows["value"]:
        # Höytiäinen's water level (1801), else ended like its other sites.
        if row["Paikka_Id"] == 1801:
            row["Tila_Id"] = state
    document, _ = catalog(tmp_path, {"Paikka": (json.dumps(rows).encode(),)})
    features = {feature["id"]: feature for feature in document["features"]}

    properties = features["SYKE-0404810"]["properties"]
    assert properties["active"] is active
    assert properties["syke"]["running_quantities"] == ("W" if active else "")


def test_a_site_without_coordinates_has_no_location(tmp_path):
    rows = json.loads(fixture("Paikka.json"))
    for row in rows["value"]:
        if row["Nro"] == "6702520":
            row["KoordErTmPohj"] = None
    document, _ = catalog(tmp_path, {"Paikka": (json.dumps(rows).encode(),)})
    (tornio,) = (f for f in document["features"] if f["id"] == "SYKE-6702520")

    assert tornio["geometry"] is None
    assert tornio["properties"]["location_source"] is None


def test_a_location_source_of_no_dataset_breaks_the_catalogs_schema(tmp_path):
    document, _ = catalog(tmp_path)
    first = document["features"][0]["properties"]

    broken = json.loads(json.dumps(document))
    broken["features"][0]["properties"] = {**first, "location_source": "fi.syke.x"}
    assert contract_errors(broken, "stations.geojson")


# --------------------------------------------------------------------------
# Files named by their paths
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("descriptor", "table", "quantity", "variable"),
    [
        (LEVEL, "Vedenkorkeus", "W", "H"),
        (DISCHARGE, "Virtaama", "Q", "Q"),
        (TEMPERATURE, "LampoPintavesi", "T", "T"),
    ],
    ids=["level", "discharge", "temperature"],
)
def test_a_year_file_is_found_again_by_its_path(descriptor, table, quantity, variable):
    path = f"{HOST_API}/{table}/0404810/1801/1957.json.gz"

    archive = ADAPTER.archive_from_path(descriptor, path)

    assert archive is not None
    assert (archive.station_code, archive.year, archive.param) == (
        "SYKE-0404810",
        1957,
        variable,
    )
    assert archive.url == year_url(quantity, 1801, 1957)
    assert _archive_from_path(descriptor.key, path) == archive


@pytest.mark.parametrize(
    "path",
    [
        f"{HOST_API}/Virtaama/0404810/1801/1957.json.gz",
        f"{HOST_API}/Vedenkorkeus/0404810/1801/1957.json",
        f"{HOST_API}/Vedenkorkeus/04048x0/1801/1957.json.gz",
        f"{HOST_API}/Vedenkorkeus/0404810/01801/1957.json.gz",
        f"{HOST_API}/Vedenkorkeus/0404810/1957.json.gz",
    ],
    ids=["other-table", "unpacked", "number", "paikka", "no-site"],
)
def test_a_path_of_no_year_of_the_level_is_none(path):
    assert ADAPTER.archive_from_path(LEVEL, path) is None


def test_the_files_are_named_by_the_stored_tables_only():
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files(LEVEL.key, stations=["SYKE-6702520"])

    assert caught.value.details["reason"] == "stored_list"


def test_a_table_is_a_file_of_the_sites_its_url_the_tables():
    archive = ADAPTER.station_file(SITES, "Havainnointi.jsonl.gz")

    assert archive is not None
    assert (archive.url, archive.server_path) == (
        f"{API}/Havainnointi",
        f"{HOST_API}/Havainnointi.jsonl.gz",
    )
    for name in ("Havainnointi.json", "Jakso.jsonl.gz"):
        assert ADAPTER.station_file(SITES, name) is None
    assert ADAPTER.station_file(LEVEL, "Paikka.jsonl.gz") is None


# --------------------------------------------------------------------------
# The station list asked live
# --------------------------------------------------------------------------


def serve_paikka(router):
    """``Paikka`` in two pages: the recorded one, then Tornio's row alone after it."""
    page = json.loads(fixture("Paikka.json"))
    rows = page["value"]
    first = {**page, "value": rows[:-1], "odata.nextLink": f"{API}/Paikka?$skip=500"}
    second = {**page, "value": rows[-1:]}
    router.get(f"{API}/Paikka?$skip=500").respond(json=second)
    router.get(f"{API}/Paikka").respond(json=first)


def test_the_live_stations_page_through_paikka():
    assert ADAPTER.live_urls("hydro") == [f"{API}/Paikka"]
    assert ADAPTER.live_urls("meteo") == []
    with respx.mock(assert_all_called=True) as router:
        serve_paikka(router)

        found = ADAPTER.live_stations("hydro", timeout=5.0)

        for call in router.calls:
            assert call.request.headers["accept"] == "application/json"
            assert call.request.headers["user-agent"].startswith("obserwator/")
    assert [item.station_code for item in found] == [
        "SYKE-0404810",
        "SYKE-1402210",
        "SYKE-6702520",
        "SYKE-7300100",
        "SYKE-G595301",
    ]


async def test_the_async_live_stations_are_the_same():
    with respx.mock(assert_all_called=True) as router:
        serve_paikka(router)

        found = await ADAPTER.live_stations_async("hydro", timeout=5.0)

    assert len(found) == 5


# --------------------------------------------------------------------------
# A download's answers
# --------------------------------------------------------------------------


def test_a_tables_pages_are_kept_as_one_container():
    archive = ADAPTER.station_file(SITES, "VedenkTasoTieto.jsonl.gz")
    assert archive is not None

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(f"{API}/VedenkTasoTieto?$skip=500").respond(
            content=fixture("VedenkTasoTieto.json")
        )
        router.get(f"{API}/VedenkTasoTieto").respond(
            content=fixture("VedenkTasoTieto-p1.json")
        )
        kept = ADAPTER.download(archive, client=client, cancel=None)

    from obserwator.store.captures import decode

    answers = decode(kept.data)
    assert [answer.address for answer in answers] == [
        f"{API}/VedenkTasoTieto",
        f"{API}/VedenkTasoTieto?$skip=500",
    ]
    assert answers[1].content == fixture("VedenkTasoTieto.json")


def test_a_next_page_off_the_table_is_refused():
    archive = ADAPTER.station_file(SITES, "Tila.jsonl.gz")
    assert archive is not None
    page = json.loads(fixture("Tila.json"))
    page["odata.nextLink"] = f"{API}/Omistaja?$skip=500"

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(f"{API}/Tila").respond(json=page)
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.download(archive, client=client, cancel=None)

    assert caught.value.details == {"url": f"{API}/Tila"}


def test_a_year_is_kept_gzip_compressed_once_read():
    archive = ADAPTER.archive_from_path(
        LEVEL, f"{HOST_API}/Vedenkorkeus/6702520/3314/2005.json.gz"
    )
    assert archive is not None
    answer = fixture("Vedenkorkeus-3314-2005.json")

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(archive.url).respond(content=answer)
        kept = ADAPTER.download(archive, client=client, cancel=None)

    assert (kept.data, kept.etag, kept.last_modified) == (packed(answer), None, None)


@pytest.mark.parametrize(
    ("name", "error"),
    [
        # Another year's answer, a page of another table.
        ("Vedenkorkeus-3314-2005.json", ObserwatorDataError),
        ("Tila.json", ObserwatorDataError),
    ],
    ids=["other-year", "other-table"],
)
def test_an_answer_of_another_year_or_table_is_not_kept(name, error):
    archive = ADAPTER.archive_from_path(
        LEVEL, f"{HOST_API}/Vedenkorkeus/6702520/3314/2006.json.gz"
    )
    assert archive is not None

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(archive.url).respond(content=fixture(name))
        with pytest.raises(error):
            ADAPTER.download(archive, client=client, cancel=None)


def test_a_query_syke_refuses_is_a_data_error_with_its_message():
    archive = ADAPTER.archive_from_path(
        TEMPERATURE, f"{HOST_API}/LampoPintavesi/7300100/1717/2025.json.gz"
    )
    assert archive is not None

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(archive.url).respond(400, content=fixture("LampoPintavesi-400.json"))
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.download(archive, client=client, cancel=None)

    assert caught.value.details["status"] == 400
    assert "Could not find a property named 'Lippu_id'" in str(caught.value)


def test_an_unknown_table_is_the_sources_failure():
    archive = ADAPTER.station_file(SITES, "Suure.jsonl.gz")
    assert archive is not None

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(f"{API}/Suure").respond(404, content=b"<html>IIS 404</html>")
        with pytest.raises(ObserwatorConnectionError) as caught:
            ADAPTER.download(archive, client=client, cancel=None)

    assert caught.value.code == "source_unavailable"
