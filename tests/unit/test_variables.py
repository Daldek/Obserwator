"""The registry of variables (ADR-043): ids, units, codes and ``obserwator-variables/1``.

Every variable a dataset holds is in the registry with the unit its files carry; each
provider's code names one variable within one of its datasets; the document of
``variables list`` names the registry in either language.
"""

from collections import defaultdict

import pytest

from obserwator._jsonable import jsonable
from obserwator.commands import run_command
from obserwator.datasets import datasets
from obserwator.exceptions import ObserwatorValidationError
from obserwator.messages import localize
from obserwator.variables import (
    VariablesDocument,
    get_variable,
    list_variables,
    source_codes,
    variables,
)

REGISTRY = {variable.id: variable for variable in variables()}
DATASETS = {descriptor.key: descriptor for descriptor in datasets(pending=True)}


def test_every_variable_of_every_dataset_is_in_the_registry_with_its_unit():
    found = {
        (descriptor.key, name): (
            unit,
            REGISTRY[name].unit if name in REGISTRY else None,
        )
        for descriptor in datasets(pending=True)
        for name, unit in descriptor.variables.items()
    }

    assert found
    assert {key: units for key, units in found.items() if units[0] != units[1]} == {}


def test_each_id_names_one_variable_and_case_tells_them_apart():
    ids = [variable.id for variable in variables()]

    assert len(ids) == len(set(ids))
    assert get_variable("Q_lstm").unit == "m3/s"
    assert get_variable("q_lstm").unit == "mm"


def test_a_code_names_one_variable_within_a_provider_and_dataset():
    named: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for variable in variables():
        for provider, sources in variable.providers.items():
            for source in sources:
                for key in source.datasets:
                    named[provider, key, source.code].add(variable.id)

    assert named
    assert {code: ids for code, ids in named.items() if len(ids) > 1} == {}


def test_every_dataset_of_a_code_is_a_dataset_of_its_provider():
    named = {
        (provider, key)
        for variable in variables()
        for provider, sources in variable.providers.items()
        for source in sources
        for key in source.datasets
    }

    assert {key for _, key in named} - set(DATASETS) == set()
    assert {
        (provider, key) for provider, key in named if DATASETS[key].provider != provider
    } == set()


def test_a_code_is_the_variable_its_dataset_says():
    assert source_codes("CHMU", "cz.chmu.meteo_daily")["SRA"] == "P"
    # One code, two variables: the daily mean and the air temperature of ten minutes.
    assert source_codes("CHMU", "cz.chmu.meteo_daily")["T"] == "Tmean"
    assert source_codes("CHMU", "cz.chmu.meteo_current")["T"] == "Tair"
    assert source_codes("CHMU", "cz.chmu.meteo_current")["SRA10M"] == "P"
    assert dict(source_codes("IMGW", "pl.imgw.hydro_current")) == {
        "stan_wody": "H",
        "przeplyw": "Q",
        "temperatura_wody": "T",
    }
    # A dataset whose files name no variable by a code of their own.
    assert dict(source_codes("IMGW", "pl.imgw.hydro_stations")) == {}


def test_an_unknown_variable_is_a_validation_error_naming_the_known_ones():
    with pytest.raises(ObserwatorValidationError) as error:
        get_variable("h")

    assert error.value.code == "validation_error"
    assert error.value.details["value"] == "h"
    assert error.value.details["allowed"] == list(REGISTRY)
    assert "h" in str(error.value)


@pytest.mark.parametrize("variable", variables(), ids=lambda variable: variable.id)
def test_every_definition_reads_in_english_and_in_polish(variable):
    english = localize(variable.definition, "en")
    polish = localize(variable.definition, "pl")

    assert english.strip() and polish.strip()
    assert english != polish
    assert variable.definition == english


def test_every_variable_has_a_label_of_its_own_in_both_languages():
    labels = {
        lang: [localize(variable.label, lang) for variable in variables()]
        for lang in ("en", "pl")
    }

    for lang, found in labels.items():
        assert all(label.strip() for label in found), lang
        assert len(set(found)) == len(found), lang  # two of one name read as one
        assert not [label for label in found if "_" in label]  # words, not an id
    assert not [en for en, pl in zip(*labels.values(), strict=True) if en == pl]
    assert localize(get_variable("H_mean").label, "pl") == "średni stan wody"


def test_the_document_names_every_variable_and_leaves_out_a_missing_standard_name():
    document = jsonable(list_variables())

    assert document["schema"] == VariablesDocument.SCHEMA == "obserwator-variables/1"
    rows = {row["id"]: row for row in document["variables"]}
    assert list(rows) == list(REGISTRY)
    assert rows["H"] == {
        "id": "H",
        "unit": "cm",
        "ucum": "cm",
        "standard_name": "water_surface_height_above_reference_datum",
        "kinds": ["hydro"],
        "label": "water level",
        "definition": localize(get_variable("H").definition, "en"),
        "providers": {
            "IMGW": [
                {"code": "COSTAN", "datasets": ["pl.imgw.hydro_daily"]},
                {"code": "stan_wody", "datasets": ["pl.imgw.hydro_current"]},
                {"code": "status/data", "datasets": ["pl.imgw.hydro_operational"]},
                {"code": "B00020S", "datasets": ["pl.imgw.hydro_telemetry"]},
            ],
            "CHMU": [
                {"code": "HD", "datasets": ["cz.chmu.hydro_daily"]},
                {
                    "code": "H",
                    "datasets": ["cz.chmu.hydro_recent", "cz.chmu.hydro_current"],
                },
                {"code": "HH", "datasets": ["cz.chmu.hydro_hourly"]},
            ],
            # ADR-048 D4: SMHI's daily water level, hydroobs parameter 3.
            "SMHI": [{"code": "3", "datasets": ["se.smhi.hydro_daily_archive"]}],
            # Syke's water level, its quantity W (ADR-048 D4).
            "SYKE": [{"code": "W", "datasets": ["fi.syke.level_daily"]}],
        },
    }
    # No CF standard name fits a water temperature, and UCUM has no okta.
    assert "standard_name" not in rows["T"]
    # ADR-047: Copernicus Marine's sea water temperature is the same T.
    assert rows["T"]["kinds"] == ["hydro", "groundwater", "sea"]
    assert rows["cloud_cover"]["ucum"] is None
    for variable in variables():
        assert ("standard_name" in rows[variable.id]) == (
            variable.standard_name is not None
        )


def test_the_gust_and_the_dew_point_name_smhis_parameters():
    # ADR-048 D4: SMHI's codes are its metobs parameters; FMI's come with its adapter.
    rows = {row["id"]: row for row in jsonable(list_variables())["variables"]}

    assert rows["wind_gust"] == {
        "id": "wind_gust",
        "unit": "m/s",
        "ucum": "m/s",
        "standard_name": "wind_speed_of_gust",
        "kinds": ["meteo"],
        "label": "wind gust",
        "definition": localize(get_variable("wind_gust").definition, "en"),
        "providers": {
            "IMGW": [{"code": "PORW", "datasets": ["pl.imgw.meteo_synop_terms"]}],
            "SMHI": [
                {
                    "code": "21",
                    "datasets": ["se.smhi.meteo_hourly_archive"],
                }
            ],
        },
    }
    assert rows["dew_point"] == {
        "id": "dew_point",
        "unit": "degC",
        "ucum": "Cel",
        "standard_name": "dew_point_temperature",
        "kinds": ["meteo"],
        "label": "dew point temperature",
        "definition": localize(get_variable("dew_point").definition, "en"),
        "providers": {
            "IMGW": [{"code": "TPTR", "datasets": ["pl.imgw.meteo_synop_terms"]}],
            "CAMELSCHMU": [
                {
                    "code": "dewpoint_temperature_2m_mean_ERA5_LAND",
                    "datasets": ["cz.camelschmu.forcing_era5land_daily"],
                }
            ],
            "SMHI": [
                {
                    "code": "39",
                    "datasets": ["se.smhi.meteo_hourly_archive"],
                }
            ],
        },
    }


def test_variables_list_gives_the_definitions_in_the_language_asked():
    result = run_command("variables list", options={})

    envelope = result.to_json()
    english = envelope["result"]
    polish = result.to_json(lang="pl")["result"]

    assert result.status == "ok"
    assert english == jsonable(list_variables())
    assert [row["id"] for row in polish["variables"]] == list(REGISTRY)
    assert {row["id"]: row["definition"] for row in polish["variables"]} == {
        variable.id: localize(variable.definition, "pl") for variable in variables()
    }
    assert {row["id"]: row["label"] for row in polish["variables"]} == {
        variable.id: localize(variable.label, "pl") for variable in variables()
    }
    # The registry is no provider's data: the envelope carries no lines.
    assert "attribution" not in envelope and "terms_notice" not in envelope
