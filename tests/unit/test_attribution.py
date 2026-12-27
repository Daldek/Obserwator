"""The attribution lines and the terms lines of provider data (ADR-012, Nogat DEV §20).

The texts are a legal contract: the IMGW-PIB terms, the PMAXTP terms, CC BY 4.0 of ČHMÚ,
PIG-PIB and ČÚZK and GUGiK's conditions of reuse prescribe them, so one test pins them
byte for byte against the table of Nogat DEV §20 (G and Z with the products and days of
the packaged borders, ADR-018); every other test takes them from `obserwator.attribution`.
One test per surface family proves that a product with provider data carries them: CSV,
JSONL, Parquet, the JSON documents of the store, the envelope, REST, MCP, the
``ATTRIBUTION.txt`` of a plain write and the human CLI output. Offline: the fixture store
and recorded answers only.
"""

import csv
import io
import json
import shutil
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from obserwator import current_version, run_command
from obserwator.api.main import app
from obserwator.attribution import (
    ORIGINS,
    Attribution,
    attribution,
    carried,
    filled,
    provisional,
    release_line,
)
from obserwator.cli.main import app as cli_app
from obserwator.config import settings
from obserwator.datasets import archive_files
from obserwator.messages import message
from obserwator.store import (
    export_archive,
    export_series,
    init_store,
    read_series,
    sync_pmaxtp,
)
from tests.contract.support import (
    ANYWHERE,
    DAILY,
    RABA,
    FakeImgw,
    load,
    trailing_lines,
)

CHMU_HYDRO = "cz.chmu.hydro_daily"
CHMU_STATION = "0-203-1-900001"
SEMIANNUAL = "pl.imgw.hydro_semiannual"
ARCHIVES = Path(__file__).parents[1] / "fixtures" / "store" / "archives"
POINT = {"latitude": 52.23, "longitude": 21.01}
IMGW = attribution("imgw")
CHMU = attribution("chmu")
DATA = Path(__file__).parents[2] / "src" / "obserwator" / "_data"
# The origins of the table of Nogat DEV §20; Gdańskie Wody's lines are drafts outside it
# until its terms give their wording (ADR-034).
STANDARD = tuple(origin for origin in ORIGINS if not provisional(origin))


def border_properties(name: str) -> dict[str, str]:
    """The properties of a packaged border (``scripts/build_borders.py``)."""
    document = json.loads((DATA / name).read_text(encoding="utf-8"))
    properties: dict[str, str] = document["features"][0]["properties"]
    return properties


def series_of(root: Path, dataset: str) -> Path:
    """The ``series.json`` of the current series version of a dataset."""
    entry = current_version(root, slot=f"series:{dataset}")
    assert entry is not None and entry.version is not None, dataset
    return Path(entry.version)


def table_of(lines) -> list[dict[str, str]]:
    """The rows of exported CSV lines (a cell may hold line feeds)."""
    return list(csv.DictReader(io.StringIO("".join(lines), newline="")))


# --------------------------------------------------------------------------
# The lines and their composition
# --------------------------------------------------------------------------


def test_the_lines_are_the_table_of_nogat_dev_20_byte_for_byte():
    imgw = "Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy"
    imgw_of = (
        "Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu "
        "Badawczego"
    )
    pmaxtp = "https://klimat.imgw.pl/opady-maksymalne"
    licence = "https://creativecommons.org/licenses/by/4.0/"
    prg = border_properties("poland_border_wgs84.geojson")
    ruian = border_properties("czechia_border_wgs84.geojson")
    table = {
        "S": f"Źródłem pochodzenia danych jest {imgw}",
        "P": f"{imgw_of} zostały przetworzone",
        "PS": f"Źródłem pochodzenia danych jest {imgw}, dane pochodzą ze strony {pmaxtp}",
        "PP": f"{imgw_of} pochodzące ze strony {pmaxtp} zostały przetworzone",
        "M": (
            "„Modele probabilistyczne opadów maksymalnych o określonym czasie trwania "
            "i prawdopodobieństwie przewyższenia – Projekt PMAXTP”, red. Bogdan "
            f"Ozga-Zieliński, {imgw}, Warszawa 2022"
        ),
        "C": (
            "Źródło danych: Český hydrometeorologický ústav (ČHMÚ), "
            f"https://opendata.chmi.cz, licencja CC BY 4.0 ({licence})"
        ),
        "CP": "Dane ČHMÚ zostały przetworzone",
        # The citation the data description of the release asks for (ECO-100)
        "L": (
            "Źródło danych: <authors> (<year>). <title> (Version <version>) [Dataset]. "
            f"Zenodo. https://doi.org/<doi>, licencja CC BY 4.0 ({licence})"
        ),
        "LP": "Dane CAMELS-PL zostały przetworzone",
        # ČHMÚ's CAMELS-CZ and ERA5-Land (ADR-073), which the table is to take in.
        "LC": (
            "Źródło danych: Krejči, J. & Nearing, G. (2025). CAMELS-CZ: A catchment "
            "attributes and meteorology dataset for large-sample studies in Czechia "
            "[Dataset]. Zenodo. https://doi.org/10.5281/zenodo.17769325, licencja "
            "CC BY-NC 4.0 (https://creativecommons.org/licenses/by-nc/4.0/)"
        ),
        "LCP": "Dane CAMELS-CZ zostały przetworzone",
        "EL": (
            "Generated using or contains modified Copernicus Climate Change Service "
            "information 2019. Neither the European Commission nor ECMWF is responsible "
            "for any use that may be made of the Copernicus information or data it "
            "contains. Muñoz Sabater, J. (2019): ERA5-Land hourly data from 1950 to "
            "present. Copernicus Climate Change Service (C3S) Climate Data Store (CDS). "
            f"DOI: 10.24381/cds.e2161bac, licencja CC BY 4.0 ({licence})"
        ),
        "E": (
            "We acknowledge the E-OBS dataset and the data providers in the ECA&D "
            "project (https://www.ecad.eu). Cornes, R., G. van der Schrier, E.J.M. van "
            "den Besselaar, and P.D. Jones. 2018: An Ensemble Version of the E-OBS "
            "Temperature and Precipitation Datasets, J. Geophys. Res. Atmos., 123. "
            "doi:10.1029/2017JD028200"
        ),
        "D": (
            "Źródło danych: G2DC-PL+ (Piniewski i in., 2020), https://doi.org/10.4121/"
            "uuid:a3bed3b8-e22a-4b68-8d75-7b87109c9feb, CC0 1.0 "
            "(https://creativecommons.org/publicdomain/zero/1.0/)"
        ),
        # <period> the years of the data, <date> the days of their capture (ADR-035)
        "W": (
            "Źródło danych: Państwowy Instytut Geologiczny – Państwowy Instytut "
            "Badawczy (PIG-PIB), Monitoring Wód Podziemnych państwowej służby "
            "geologicznej (wytworzono <period>, pozyskano <date>), licencja CC BY 4.0 "
            f"({licence})"
        ),
        "WP": "Dane PIG-PIB zostały przetworzone",
        # <period> the year of creation, <date> the day of the download of the file
        "G": (
            "Źródło: Główny Urząd Geodezji i Kartografii – GUGiK, PRG (wytworzono "
            f"{prg['created'][:4]}, pozyskano {prg['acquired']}); dane przetworzone"
        ),
        "Z": (
            "Źródło: Český úřad zeměměřický a katastrální (ČÚZK), RÚIAN (pozyskano "
            f"{ruian['acquired']}), licencja CC BY 4.0 ({licence}); dane przetworzone"
        ),
        "RD": "Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations",
        "RH": (
            "Regulamin serwisu hydrologicznego IMGW-PIB: https://hydro.imgw.pl/#/regulamin"
        ),
        "RK": f"Regulamin danych PMAXTP: {pmaxtp}",
        "RE": "Regulamin danych E-OBS: https://www.ecad.eu/documents/ECAD_datapolicy.pdf",
        "RW": (
            "Regulamin danych PIG-PIB: https://www.pgi.gov.pl/rejestry-i-bazy-danych-"
            "geologicznych/zasady-korzystania-z-isp.html"
        ),
        # SMHI's H and HP (Nogat DEV §20 since ECO-109; order 10, after CM).
        "H": (
            "Źródło danych: Sveriges meteorologiska och hydrologiska institut (SMHI), "
            f"https://opendata.smhi.se, licencja CC BY 4.0 ({licence})"
        ),
        "HP": "Dane SMHI zostały przetworzone",
        # Syke's Y and YP (order 11, after SMHI): the licensor's and the data's names.
        "Y": (
            "Źródło danych: Suomen ympäristökeskus (Syke), Hydrologiarajapinta, "
            f"licencja CC BY 4.0 ({licence})"
        ),
        "YP": "Dane Syke zostały przetworzone",
        # FMI's F and FP (order 12, after Syke).
        "F": (
            "Źródło danych: Ilmatieteen laitos (FMI), https://opendata.fmi.fi, "
            f"licencja CC BY 4.0 ({licence})"
        ),
        "FP": "Dane FMI zostały przetworzone",
        # Copernicus Marine's credit of its licence's 2.4(a): one line for every
        # product, no processed text, no terms line (Nogat DEV-20.14, ECO-104).
        "CM": (
            "Generated using E.U. Copernicus Marine Service Information; "
            "https://doi.org/10.48670/moi-00032"
        ),
    }
    # The notice follows PIG-PIB's lines (ADR-034 D10; a state service, but no
    # hydro-meteorological one).
    notice = str(message("datasets.source_notice_pig", lang="pl"))

    every = attribution(*STANDARD)
    filled = attribution("pig", processed=False, period="2025–2026", date="2026-11-25")

    marks = (
        *("S", "P", "PS", "PP", "M", "C", "CP", "L", "LP", "E", "D"),
        *("W", "WP"),
    )
    assert every.attribution == (
        *(table[mark] for mark in marks),
        notice,
        table["CM"],
        table["H"],
        table["HP"],
        table["Y"],
        table["YP"],
        table["F"],
        table["FP"],
        table["G"],
        table["Z"],
        table["LC"],
        table["LCP"],
        table["EL"],
    )
    assert every.terms_notice == tuple(
        table[mark] for mark in ("RD", "RH", "RK", "RE", "RW")
    )
    assert filled.attribution == (
        table["W"].replace("<period>", "2025–2026").replace("<date>", "2026-11-25"),
        notice,
    )
    # L is the citation of the release a product's data come from, as Nogat DEV §20
    # quotes it for 2.1.0 (DEV-20.12, ECO-100).
    release = attribution("camels_pl", processed=False, release="2.1.0")
    assert release == Attribution(
        (
            table["S"],
            table["P"],
            "Źródło danych: Brzezińska, W., Marcinkowski, P., Dolich, A., Perz, A. E., "
            "Maharjan, A., Piniewski, M., Kardel, I., Loritz, R., & Wrzesiński, D. "
            "(2026). CAMELS-PL: hydro-meteorological time series and landscape "
            "attributes for 869 catchments in Poland (Version 2.1.0) [Dataset]. Zenodo. "
            f"https://doi.org/10.5281/zenodo.23275336, licencja CC BY 4.0 ({licence})",
        ),
        (table["RD"],),
    )


def test_gdanskiewody_drafts_follow_the_lines_and_the_terms_of_the_standard():
    standard = attribution(*STANDARD)
    draft, processed, notice = (
        str(message("legal.gdanskiewody_attribution")),
        str(message("legal.gdanskiewody_processed_attribution")),
        str(message("datasets.source_notice_gdanskiewody", lang="pl")),
    )
    terms = str(message("legal.gdanskiewody_terms"))

    every = attribution(*ORIGINS)

    assert (*STANDARD, "gdanskiewody") == ORIGINS
    # Its text, its processed line, then the notice (in Polish, as the lines), each
    # after every line of the standard; its terms line after RD, RH and RK.
    assert every.attribution == (*standard.attribution, draft, processed, notice)
    assert every.terms_notice == (*standard.terms_notice, terms)
    assert attribution("gdanskiewody", processed=False) == Attribution(
        (draft, notice), (terms,)
    )


def test_a_verbatim_copy_carries_the_source_lines_and_processed_data_add_theirs():
    # fmt: off
    (
        s, p, ps, pp, m, c, cp, cl, clp, e, d, w, wp, wn, cm,
        h, hp, y, yp, f, fp, g, z, lc, lcp, el,
    ) = attribution(*STANDARD).attribution
    # fmt: on
    rd, rh, rk, re_, rw = attribution(*STANDARD).terms_notice

    assert [
        (attribution(origin, processed=False), attribution(origin))
        for origin in STANDARD
    ] == [
        (Attribution((s,), (rd,)), Attribution((s, p), (rd,))),
        (Attribution((s,), (rh,)), Attribution((s, p), (rh,))),
        (Attribution((ps, m), (rk,)), Attribution((ps, pp, m), (rk,))),
        (Attribution((c,)), Attribution((c, cp))),
        # CAMELS-PL carries IMGW-PIB's S, P and RD, whose gauges its values are of.
        (Attribution((s, p, cl), (rd,)), Attribution((s, p, cl, clp), (rd,))),
        # CAMELS-CZ: LC, then LCP; what it took from ČHMÚ it had processed (ADR-073).
        (Attribution((lc,)), Attribution((lc, lcp))),
        (Attribution((c, cp)), Attribution((c, cp))),
        (Attribution((e,), (re_,)), Attribution((e,), (re_,))),
        (Attribution((el,)), Attribution((el,))),
        (Attribution((d,)), Attribution((d,))),
        (Attribution((w, wn), (rw,)), Attribution((w, wp, wn), (rw,))),
        # CM credits a verbatim copy and processed data alike (ADR-047).
        (Attribution((cm,)), Attribution((cm,))),
        # SMHI: H, then HP once processed (ADR-048 D10).
        (Attribution((h,)), Attribution((h, hp))),
        # Syke: Y, then YP once processed (ADR-048 D10).
        (Attribution((y,)), Attribution((y, yp))),
        # FMI: F, then FP once processed (ADR-048 D10).
        (Attribution((f,)), Attribution((f, fp))),
        # The packaged borders exist only processed: G and Z say so themselves
        (Attribution((g,)), Attribution((g,))),
        (Attribution((z,)), Attribution((z,))),
    ]
    assert attribution() == Attribution() and not attribution()


def test_lines_merge_once_in_the_order_of_the_standard_and_round_trip():
    every = attribution(*STANDARD)
    reversed_merge = (
        attribution("cuzk")
        | attribution("gugik")
        | attribution("fmi")
        | attribution("syke")
        | attribution("smhi")
        | attribution("cmems")
        | attribution("pig")
        | attribution("g2dc_pl")
        | attribution("era5_land")
        | attribution("e_obs")
        | attribution("camels_cz_chmu")
        | attribution("camels_cz")
        | attribution("camels_pl")
        | attribution("chmu")
        | attribution("pmaxtp")
        | attribution("imgw_hydro")
        | attribution("imgw")
    )

    assert reversed_merge == every
    assert every | every == every
    # A line of another tool follows the known ones, each once.
    foreign = Attribution(("Dane przetworzone w programie X",))
    assert (foreign | IMGW).attribution == (*IMGW.attribution, *foreign.attribution)
    # JSON fields: no empty terms_notice (ČHMÚ data), nothing without lines.
    assert CHMU.fields() == {"attribution": list(CHMU.attribution)}
    assert IMGW.fields() == {
        "attribution": list(IMGW.attribution),
        "terms_notice": list(IMGW.terms_notice),
    }
    assert Attribution().fields() == {}
    # The lines of a file read back, empty lines skipped.
    for lines in (every, IMGW, CHMU, foreign | IMGW, Attribution()):
        assert Attribution.from_lines([*lines.lines, ""]) == lines
        assert Attribution.from_lines(reversed(lines.lines)) == lines
    # Another tool's terms line, of the form of DEV §20, is read back as one
    theirs = "Regulamin danych X: https://example.org/terms"
    assert Attribution.from_lines([*IMGW.lines, theirs]).terms_notice == (
        *IMGW.terms_notice,
        theirs,
    )


# The lines of IMGW-PIB data of hydro.imgw.pl as products stored before ECO-065 hold
# them: H, N and the terms lines that did not name their terms
H = "Dane pochodzą z serwisu hydrologicznego IMGW-PIB https://hydro.imgw.pl"
N = (
    "Dane IMGW-PIB można wykorzystywać nieodpłatnie do celów prywatnych "
    "(niezarobkowych). Wykorzystanie w działalności gospodarczej, na stronach "
    "z reklamami lub do celów wymienionych w regulaminie (m.in. planowanie w "
    "gospodarowaniu wodami, art. 317 Prawa wodnego) wymaga umowy z IMGW-PIB."
)
OLD = Attribution(
    (*IMGW.attribution, H),
    (
        N,
        "Regulamin: https://danepubliczne.imgw.pl/regulations",
        "Regulamin: https://hydro.imgw.pl/#/regulamin",
    ),
)


# CP as Obserwator and Hydrolog wrote it before ECO-071, naming the processing
OLD_CP = (
    "Dane ČHMÚ zostały przetworzone (normalizacja i zmiana formatu)",
    "Dane ČHMÚ zostały przetworzone (obliczenia hydrologiczne programem Hydrolog)",
)


def test_a_stored_product_carries_the_derived_lines_and_its_producers_own_only():
    own = "Dane przetworzone w programie X"
    stored = Attribution((*OLD.attribution, own), OLD.terms_notice)

    assert carried(OLD, "imgw", "imgw_hydro") == attribution("imgw", "imgw_hydro")
    assert carried(stored, "chmu") == attribution("chmu") | Attribution((own,))
    # An ATTRIBUTION.txt written before ECO-065 is read back without its retired lines
    assert Attribution.from_lines(OLD.lines) == Attribution(IMGW.attribution)


def test_an_old_cp_naming_the_processing_is_read_as_cp_once():
    (_, cp) = CHMU.attribution
    old = Attribution((*CHMU.attribution[:1], *OLD_CP))

    assert old == CHMU
    assert carried(old, "chmu") == CHMU
    assert Attribution.from_lines([*OLD_CP, *CHMU.lines]) == CHMU
    # Merged with other lines it takes CP's place in the order of the standard
    assert Attribution((*OLD_CP, CHMU.attribution[0])) | IMGW == IMGW | CHMU
    # Only CP with its processing in parentheses: other lines stay as they are
    other = (f"{cp}.", f"{cp} (bez nawiasu zamykającego", f"Uwaga: {OLD_CP[0]}")
    assert Attribution(other).attribution == other


def old_l(version: str, doi: str) -> str:
    """L as Nogat standards 1.2 to 1.5 worded it (Obserwator 3.4, Kartograf 0.9)."""
    return (
        f"Źródło danych: CAMELS-PL {version} (Brzezińska i in., 2026), "
        f"https://doi.org/{doi}, licencja CC BY 4.0 "
        "(https://creativecommons.org/licenses/by/4.0/)"
    )


def test_an_old_l_is_read_as_the_full_l_of_the_release_its_doi_names():
    new, old = release_line("2.1.0"), old_l("2.1.0", "10.5281/zenodo.23275336")
    camels = attribution("camels_pl", release="2.1.0")
    # A product stored with the old L: S, P, the old L, LP and RD
    stored = tuple(old if line == new else line for line in camels.attribution)

    assert old in stored
    assert Attribution(stored, camels.terms_notice) == camels
    assert Attribution.from_lines([*stored, *camels.terms_notice]) == camels
    # Both forms of one release are one L, in full, in L's place of the order
    assert Attribution((old, new)).attribution == (new,)
    assert Attribution((old,)) | IMGW == Attribution(
        (*IMGW.attribution, new), IMGW.terms_notice
    )
    assert filled([old, *IMGW.attribution]) == (new,)
    # The DOI names the release, whatever version the old line gives
    assert Attribution((old_l("2.1.0", "10.5281/zenodo.23102156"),)).attribution == (
        release_line("2.0.0"),
    )
    # Distinct releases stay apart; a DOI of no supported release keeps its line
    assert Attribution(
        (old_l("2.0.0", "10.5281/zenodo.23102156"), old)
    ).attribution == (release_line("2.0.0"), new)
    unknown = old_l("2.2.0", "10.5281/zenodo.99999999")
    assert Attribution((unknown,)).attribution == (unknown,)


# --------------------------------------------------------------------------
# Surfaces
# --------------------------------------------------------------------------


def test_csv_of_series_export_has_one_line_per_cell_and_joins_the_rest_into_one_row(
    fixture_root,
):
    imgw_rows = table_of(export_series(root=fixture_root, dataset=DAILY, station=RABA))
    chmu_rows = table_of(
        export_series(root=fixture_root, dataset=CHMU_HYDRO, station=CHMU_STATION)
    )
    day = next(iter(read_series(root=fixture_root, dataset=DAILY, station=RABA))).date
    (single,) = table_of(
        export_series(
            root=fixture_root, dataset=DAILY, station=RABA, start=day, end=day
        )
    )

    assert len(imgw_rows) > 2 and trailing_lines(imgw_rows) == IMGW
    assert [(row["attribution"], row["terms_notice"]) for row in imgw_rows[:3]] == [
        (IMGW.attribution[0], IMGW.terms_notice[0]),
        (IMGW.attribution[1], ""),
        ("", ""),
    ]
    # CC BY 4.0 data: C and CP, no IMGW-PIB terms lines.
    assert trailing_lines(chmu_rows) == CHMU
    assert not any(row["terms_notice"] for row in chmu_rows)
    # A table of one row holds every line of a column in its one cell.
    assert (single["attribution"], single["terms_notice"]) == (
        "\n".join(IMGW.attribution),
        "\n".join(IMGW.terms_notice),
    )


def test_store_export_carries_the_lines_in_csv_columns_and_the_first_jsonl_object(
    fixture_raw_root,
):
    (archive,) = archive_files(DAILY, years=2024)
    version = current_version(
        fixture_raw_root,
        slot=f"archive:{DAILY}:{archive.server_path.split('/', 2)[-1]}",
    ).version

    rows = table_of(export_archive(version))
    objects = [json.loads(line) for line in export_archive(version, format="jsonl")]

    assert list(rows[0])[-2:] == ["attribution", "terms_notice"]
    assert trailing_lines(rows) == IMGW
    first, *others = objects
    assert {key: first[key] for key in IMGW.fields()} == IMGW.fields()
    assert not any("attribution" in item or "terms_notice" in item for item in others)


def test_parquet_files_of_a_series_hold_the_lines_as_json_arrays(fixture_root):
    for dataset, station, lines in (
        (DAILY, RABA, IMGW),
        (CHMU_HYDRO, CHMU_STATION, CHMU),
    ):
        version = series_of(fixture_root, dataset).parent
        metadata = pq.read_schema(version / "stations" / f"{station}.parquet").metadata

        assert json.loads(metadata[b"attribution"]) == list(lines.attribution)
        # Without IMGW-PIB data there is no terms notice, as in JSON.
        terms = metadata.get(b"terms_notice")
        assert (terms and json.loads(terms)) == (list(lines.terms_notice) or None)


def test_json_documents_of_the_store_carry_the_lines_at_the_top(
    fixture_root, tmp_path, respx_mock
):
    FakeImgw(respx_mock).publish_pmaxtp("pmaxtp_pot_first")
    cell = sync_pmaxtp(init_store(tmp_path / "store"), **POINT).version
    catalogs = fixture_root / "stations" / "versions"

    documents = {
        "series.json IMGW-PIB": (load(series_of(fixture_root, DAILY)), IMGW),
        "series.json ČHMÚ": (load(series_of(fixture_root, CHMU_HYDRO)), CHMU),
        # Built without the static locations: no hydro.imgw.pl lines; the locations
        # checked against the packaged borders (ADR-018).
        "stations.geojson IMGW-PIB": (
            load(next(catalogs.glob("imgw_stations/*/stations.geojson"))),
            IMGW | attribution("gugik"),
        ),
        "stations.geojson ČHMÚ": (
            load(next(catalogs.glob("chmu_stations/*/stations.geojson"))),
            CHMU | attribution("cuzk"),
        ),
        "cell.json": (load(cell), attribution("pmaxtp")),
    }

    for name, (document, lines) in documents.items():
        assert {key: document.get(key) for key in ("attribution", "terms_notice")} == {
            "attribution": list(lines.attribution),
            "terms_notice": list(lines.terms_notice) or None,
        }, name


def test_the_envelope_has_the_lines_of_data_commands_only(fixture_root):
    read = run_command(
        "series read",
        options={"root": fixture_root, "dataset": DAILY, "station": RABA, "limit": 1},
    )
    listed = run_command("datasets list", options={})

    assert (read.attribution, read.terms_notice) == (
        IMGW.attribution,
        IMGW.terms_notice,
    )
    document = read.to_json()
    keys = list(document)
    assert keys[keys.index("result") + 1 : keys.index("notices")] == [
        "attribution",
        "terms_notice",
    ]
    assert {key: document[key] for key in IMGW.fields()} == IMGW.fields()
    # The registry is no provider data: no lines, no empty fields.
    assert (listed.attribution, listed.terms_notice) == ((), ())
    assert not {"attribution", "terms_notice"} & set(listed.to_json())


def test_rest_answers_carry_the_lines_in_the_body_and_the_stream_headers(
    fixture_root, monkeypatch
):
    monkeypatch.setattr(settings, "root", fixture_root)
    client = TestClient(app)
    query = {"dataset": DAILY, "station": RABA}

    body = client.get("/api/v1/series/read", params={**query, "limit": "1"}).json()
    stream = client.get("/api/v1/series/export", params=query)

    assert {key: body.get(key) for key in IMGW.fields()} == IMGW.fields()
    assert stream.status_code == 200, stream.text
    for header, lines in (
        ("x-obserwator-attribution", IMGW.attribution),
        ("x-obserwator-terms-notice", IMGW.terms_notice),
    ):
        assert stream.headers[header].isascii()  # HTTP headers are Latin-1
        assert json.loads(stream.headers[header]) == list(lines)


async def test_an_mcp_tool_result_has_the_lines_in_its_structured_content(
    fixture_root, tmp_path, monkeypatch
):
    pytest.importorskip("mcp")
    from mcp import Client

    from obserwator.mcp.server import create_server

    monkeypatch.delenv("OBSERWATOR_ROOT", raising=False)
    root = tmp_path / "store"
    shutil.copytree(fixture_root, root)
    arguments = {"root": str(root), "dataset": DAILY, "station": RABA, "limit": 1}

    async with Client(create_server(mode="read", allow_dirs=ANYWHERE)) as client:
        result = await client.call_tool("obserwator_series_read", arguments)

    assert result.is_error is False
    document = result.structured_content
    assert {key: document[key] for key in IMGW.fields()} == IMGW.fields()


def test_a_plain_write_merges_its_lines_into_the_attribution_file(respx_mock, tmp_path):
    # Every file of the half-year archives answers with the fixture archive.
    files = archive_files(SEMIANNUAL, years=2024)
    body = (ARCHIVES / files[0].server_path).read_bytes()
    for archive in files:
        respx_mock.get(archive.url).respond(content=body)
    FakeImgw(respx_mock).publish_pmaxtp("pmaxtp_pot_first")
    out = tmp_path / "out"
    target = out / "ATTRIBUTION.txt"
    verbatim = attribution("imgw", processed=False)

    downloaded = run_command(
        "datasets download",
        options={"dataset": SEMIANNUAL, "years": 2024, "output_dir": out},
    )
    first = target.read_bytes()
    cell = sync_pmaxtp(output_dir=out, **POINT)

    # A verbatim copy of archives: S, then N and RD; UTF-8, LF after each line.
    assert (downloaded.attribution, downloaded.terms_notice) == (
        verbatim.attribution,
        verbatim.terms_notice,
    )
    assert downloaded.result.files[-1].path == target
    assert first == "".join(f"{line}\n" for line in verbatim.lines).encode("utf-8")
    # A later write into the same directory merges its lines in, no conflict.
    merged = verbatim | attribution("pmaxtp")
    assert target.read_text(encoding="utf-8") == "".join(
        f"{line}\n" for line in merged.lines
    )
    assert (cell.files[-1].path, cell.files[-1].status) == (target, "replaced")


def test_the_human_cli_output_prints_the_lines_after_the_result(fixture_root):
    printed = CliRunner().invoke(
        cli_app,
        [
            *("series", "read", "--root", str(fixture_root)),
            *("--dataset", DAILY, "--station", RABA, "--limit", "1"),
            *("--lang", "en"),
        ],
    )

    assert printed.exit_code == 0, printed.output
    lines = printed.stdout.splitlines()
    start = lines.index(str(message("cli.human_attribution", lang="en"))) + 1
    assert [line.strip() for line in lines[start : start + len(IMGW.lines)]] == list(
        IMGW.lines
    )
    assert all(line != line.lstrip() for line in lines[start : start + len(IMGW.lines)])
