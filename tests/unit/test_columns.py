"""``series columns`` (ADR-078): what each column of a file of a series holds."""

import csv
import json
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from obserwator import describe_columns, export_hec, export_series
from obserwator.api.main import app
from obserwator.commands import _SERIES_DATASETS, run_command, validate_command
from obserwator.datasets import get_dataset
from obserwator.exceptions import ObserwatorValidationError
from obserwator.messages import localize
from obserwator.models import Flag, Precision, Tier
from obserwator.store.hec import _hec_datasets
from obserwator.testing import build_series_csv
from tests.unit.test_exports import schema_errors
from tests.unit.test_hec import RABA, root, september
from tests.unit.test_public_schemas import example

__all__ = ["root"]

FILES = [
    "pl.imgw.hydro_daily",
    "cz.chmu.meteo_daily",
]


def words(document, lang="pl"):
    """The meaning of each column by its name, in one language."""
    return {c.name: localize(c.meaning, lang) for c in document.columns}


def codes(document, name):
    (column,) = [c for c in document.columns if c.name == name]
    return {v.value: localize(v.meaning, "en") for v in column.values or ()}


def exported(fixture_root, dataset, **options):
    station = next(
        item.station_code
        for item in run_command(
            "series summary", options={"root": fixture_root, "dataset": dataset}
        ).result
    )
    return "".join(
        export_series(root=fixture_root, dataset=dataset, station=station, **options)
    )


@pytest.mark.parametrize("year_type", [None, "both"])
@pytest.mark.parametrize("dataset", FILES)
def test_the_columns_are_those_of_the_file_in_its_order(
    fixture_root, dataset, year_type
):
    options = {"year_type": year_type}
    table = exported(fixture_root, dataset, **options)
    document = json.loads(exported(fixture_root, dataset, format="json", **options))

    described = describe_columns(dataset=dataset, **options)
    in_json = describe_columns(dataset=dataset, format="json", **options)

    assert [c.name for c in described.columns] == next(csv.reader(table.splitlines()))
    assert [c.name for c in in_json.columns] == list(document["columns"])
    units = {name: item["unit"] for name, item in document["variables"].items()}
    assert {c.name: c.unit for c in in_json.columns if c.unit} == units


def test_the_columns_of_an_hourly_file_are_those_of_the_file(tmp_path):
    path = build_series_csv(
        tmp_path / "h.csv", dataset="pl.imgw.hydro_subdaily", year_type="both"
    )

    described = describe_columns(dataset="pl.imgw.hydro_subdaily", year_type="both")

    header = next(csv.reader(path.read_text("utf-8").splitlines()))
    assert [c.name for c in described.columns] == header


@pytest.mark.parametrize("dataset", _SERIES_DATASETS)
def test_every_column_of_every_series_has_words_in_both_languages(dataset):
    for form in ("csv", "json", "parquet"):
        document = describe_columns(dataset=dataset, format=form)
        polish, english = words(document), words(document, "en")
        assert len(polish) == len(document.columns)
        assert all(polish.values()) and all(english.values())
        assert not [name for name in polish if polish[name] == english[name]]
    descriptor = get_dataset(dataset)
    variables = {c.name for c in document.columns if c.unit is not None}
    assert variables == {f"{v} [{u}]" for v, u in descriptor.variables.items()}


def test_every_code_of_obserwators_own_columns_has_a_meaning():
    daily = describe_columns(dataset="pl.imgw.hydro_daily")
    hourly = describe_columns(dataset="pl.imgw.hydro_subdaily")
    half_years = describe_columns(dataset="pl.imgw.hydro_semiannual")

    assert set(codes(daily, "H_flag")) == set(get_args(Flag))
    assert set(codes(hourly, "Q_tier")) == set(get_args(Tier))
    assert set(codes(half_years, "H_max_start_precision")) == set(get_args(Precision))
    assert set(codes(half_years, "period")) == {"winter", "summer", "annual"}


def test_a_providers_codes_have_the_words_of_its_own_dictionary():
    chmu = describe_columns(dataset="cz.chmu.meteo_daily")
    smhi = describe_columns(dataset="se.smhi.hydro_daily")
    syke = describe_columns(dataset="fi.syke.hydro_daily")

    assert codes(chmu, "P_quality")["3"] == "estimated value"
    assert set(codes(chmu, "snow_cover_quality")) == set("012345")
    assert set(codes(chmu, "P_source_flag")) == {"M", "T"}
    # ČHMÚ's dictionary has no flag of a temperature: none is guessed.
    (tmax,) = [c for c in chmu.columns if c.name == "Tmax_source_flag"]
    assert tmax.values is None
    assert codes(smhi, "Q_source_flag")["Y"] == "suspicious or roughly controlled"
    assert codes(syke, "H_source_flag")["*"] == "interpolated"


@pytest.mark.parametrize(
    ("dataset", "variable", "hours"),
    [
        ("cz.chmu.meteo_daily", "Tmean", "od 0:00 do 24:00 UTC"),
        (
            "cz.chmu.meteo_daily",
            "P",
            "od 06:00 UTC dnia z kolumny date do 06:00 UTC dnia następnego",
        ),
        (
            "se.smhi.hydro_daily",
            "Q",
            "od 22:00 UTC dnia poprzedniego do 22:00 UTC dnia z kolumny date",
        ),
        ("cz.chmu.meteo_daily", "snow_cover", "jeden odczyt o godzinie 06:00 UTC"),
        ("cz.chmu.hydro_daily", "H", "dostawca ich nie podaje"),
        (
            "pl.imgw.hydro_daily",
            "H",
            "do 2009-10-31: dostawca ich nie podaje; "
            "od 2009-11-01: od 0:00 do 24:00 UTC",
        ),
    ],
)
def test_the_hours_of_a_day_are_said_in_a_sentence(dataset, variable, hours):
    document = describe_columns(dataset=dataset, variables=[variable])

    (value,) = [c for c in document.columns if c.unit is not None]
    assert localize(value.meaning, "pl").endswith(f". Godziny doby: {hours}")


def test_the_station_and_the_range_change_no_column():
    plain = describe_columns(dataset="pl.imgw.hydro_daily")

    assert (
        plain
        == run_command(
            "series columns",
            options={
                "dataset": "pl.imgw.hydro_daily",
                "station": RABA,
                "start": "2024-01-01",
                "end": "2024-12-31",
                "format": "csv",
            },
        ).result
    )


@pytest.mark.parametrize("dataset", _hec_datasets())
def test_a_file_for_hec_has_its_records_and_the_parts_of_their_pathname(dataset):
    table = describe_columns(dataset=dataset, program="ras")
    dss = describe_columns(dataset=dataset, program="hms", form="dss")

    assert [(c.name, c.unit) for c in dss.columns] == [("STAGE", "m"), ("FLOW", "m3/s")]
    assert table.columns == dss.columns
    assert table.parts is None
    assert [part.name for part in dss.parts or ()] == list("ABCDEF")
    daily = get_dataset(dataset).time_unit == "day"
    assert ("PER-AVER" if daily else "INST-VAL") in dss.columns[0].meaning


def test_the_columns_of_hec_are_those_of_the_export(root):
    options = {"dataset": "pl.imgw.hydro_daily", "variables": ["Q", "H"]}
    options["program"] = "ras"
    result = export_hec(
        root=root, station=RABA, start=september(7), end=september(10), **options
    )

    described = describe_columns(**options)

    assert [(c.name, c.unit) for c in described.columns] == [
        (c.parameter, c.unit) for c in result.columns
    ]


@pytest.mark.parametrize(
    ("stage", "said"),
    [
        ("elevation", "jako rzędna: H plus zero wodowskazu"),
        ("gauge", "nad zerem wodowskazu, nie rzędna"),
        (None, "gdy zero wodowskazu stacji jest znane"),
    ],
)
def test_the_stage_says_whether_it_is_an_elevation(stage, said):
    document = describe_columns(
        dataset="pl.imgw.hydro_daily", variables=["H"], program="ras", stage=stage
    )

    assert said in localize(document.columns[0].meaning, "pl")


@pytest.mark.parametrize(
    ("options", "option"),
    [
        ({"program": "ras", "year_type": "both"}, "year_type"),
        ({"program": "ras", "format": "csv"}, "format"),
        ({"stage": "gauge"}, "stage"),
        ({"form": "dss"}, "form"),
        ({"format": "xlsx"}, "format"),
        ({"year_type": "water"}, "year_type"),
        ({"program": "mike"}, "program"),
        ({"program": "ras", "tz": "UTC+01:00"}, "tz"),
    ],
)
def test_an_option_of_the_other_file_is_refused(options, option):
    with pytest.raises(ObserwatorValidationError) as error:
        describe_columns(dataset="pl.imgw.hydro_daily", **options)

    assert error.value.details["option"] == option


def test_the_level_of_imgw_is_not_called_a_mean_of_every_day():
    before = (
        "Przed 2009-11-01 dobowy stan wody IMGW-PIB jest przeważnie odczytem z 6:00"
    )
    imgw, chmu = (
        words(describe_columns(dataset=dataset, program="ras"))
        for dataset in ("pl.imgw.hydro_daily", "cz.chmu.hydro_daily")
    )

    assert before in imgw["STAGE"]
    assert before not in imgw["FLOW"]
    assert before not in chmu["STAGE"]


def test_rest_answers_in_the_language_of_the_request():
    client = TestClient(app)
    path = "/api/v1/series/columns?dataset=pl.imgw.hydro_daily&variables=Q"

    polish = client.get(path, headers={"Accept-Language": "pl"})
    english = client.get(path)

    assert polish.headers["content-language"] == "pl"
    first = [a.json()["result"]["columns"][2]["meaning"] for a in (polish, english)]
    assert first == [
        "Rok hydrologiczny: od 1 listopada do 31 października, "
        "oznaczony rokiem, w którym się kończy",
        "The hydrological year: 1 November to 31 October, named after the year it "
        "ends in",
    ]
    assert polish.headers["cache-control"].endswith("max-age=86400")


@pytest.mark.parametrize(
    ("dataset", "options", "option"),
    [
        ("pl.imgw.hydro_daily", {"variables": ["P"]}, "variables"),
        ("pl.imgw.hydro_semiannual", {"year_type": "calendar"}, "year_type"),
        ("pl.imgw.hydro_semiannual", {"program": "ras"}, "dataset"),
        ("pl.imgw.hydro_daily", {"program": "hms"}, "variables"),
        (
            "pl.imgw.hydro_daily",
            {"program": "ras", "tz": "UTC+01:00"},
            "tz",
        ),
    ],
)
def test_what_depends_on_the_dataset_is_refused_before_a_run(dataset, options, option):
    """Rules of the catalog, as of the exports: no schema of the options says them."""
    with pytest.raises(ObserwatorValidationError) as error:
        validate_command("series columns", options={"dataset": dataset, **options})

    assert error.value.details["option"] == option


@pytest.mark.parametrize("options", [{}, {"program": "ras", "form": "dss"}])
def test_the_document_follows_its_schema(options):
    result = run_command(
        "series columns", options={"dataset": "pl.imgw.hydro_daily", **options}
    )

    for lang in ("en", "pl"):
        document = result.to_json(lang=lang)["result"]
        assert schema_errors(document, "obserwator-columns-1") == []
    assert schema_errors(example("obserwator-columns-1"), "obserwator-columns-1") == []
