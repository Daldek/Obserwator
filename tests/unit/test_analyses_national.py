"""
The analyses of the daily series of SMHI, Syke and FMI (ADR-048, Obserwator 3.9.0).

Their daily hydrological series get every analysis of the station's own record,
not ČHMÚ's catalog thresholds nor the half-year characteristics (IMGW-PIB's file
or the one Obserwator computes for ČHMÚ); their daily meteorological series get
every meteorological analysis, each read alone (no joined record). A station's
digests name only its provider's datasets, so adding them recomputes no other
provider's results.
"""

import json
import tempfile
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from obserwator import analysis_definitions
from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.attribution import Attribution, attribution
from obserwator.config import settings
from obserwator.datasets import get_dataset
from obserwator.store import analysis_registry as registry
from obserwator.store import build_analyses, build_series, check_analyses, init_store
from obserwator.store.analyses import _plan, list_analyses
from obserwator.store.analysis_registry import definition_digest
from tests.contract.support import use_fake_programs
from tests.unit.test_parsing_smhi import fixture
from tests.unit.test_series_smhi import HYDRO_DAILY, store

HYDRO = ("se.smhi.hydro_daily", "fi.syke.hydro_daily")
METEO = ("se.smhi.meteo_daily", "fi.fmi.meteo_daily")
# ČHMÚ's thresholds of its catalog entries (a pick without an analysis).
CATALOG_THRESHOLDS = {
    f"threshold_events.{variable}.{key}"
    for variable in ("H", "Q")
    for key in ("spa1", "spa2", "spa3", "q50", "drought")
}
HALF_YEARS = {
    "characteristic.H.half_years",
    "characteristic.Q.half_years",
    "characteristic.T.half_years",
    "homogeneity.Q.winter",
    "homogeneity.Q.summer",
}

# The roses of the wind read an hourly series (ADR-077).
DAILY_METEO = {
    item.id for item in analysis_definitions(kind="meteo") if not item.stored_only
}


def planned(kind, held):
    holdings = {key: frozenset(variables) for key, variables in held.items()}
    return {
        item.definition.id: item
        for item in _plan(kind, holdings, {}, analysis_definitions(kind=kind))
    }


def reads(ids, variable):
    """The analyses of ``ids`` whose series file needs ``variable``, or depend on one."""
    found = set()
    for definition in analysis_definitions():  # dependencies first
        if definition.id in ids and (
            any(
                variable in item.variables
                for variant in definition.variants
                for item in variant.inputs
            )
            or any(depends in found for depends in definition.depends_on)
        ):
            found.add(definition.id)
    return found


def use_inputs(monkeypatch, keep):
    """The registry with only the datasets ``keep`` allows in each input."""

    def kept(keys):
        return tuple(key for key in keys if keep(key))

    found = registry._with_levels(
        [
            replace(
                definition,
                variants=tuple(
                    replace(
                        variant,
                        inputs=tuple(
                            replace(
                                item,
                                datasets=kept(item.datasets),
                                joined=kept(item.joined),
                            )
                            for item in variant.inputs
                        ),
                    )
                    for variant in definition.variants
                ),
            )
            for definition in analysis_definitions()
        ]
    )
    monkeypatch.setattr(registry, "_DEFINITIONS", found)
    monkeypatch.setattr(registry, "_BY_ID", {item.id: item for item in found})


def digests(provider):
    return {
        item.id: definition_digest(item.id, provider) for item in analysis_definitions()
    }


def test_another_providers_dataset_changes_no_digest_of_a_station(monkeypatch):
    now = {provider: digests(provider) for provider in ("IMGW", "CHMU", "SMHI")}

    # The registry without SMHI's, Syke's and FMI's datasets: IMGW-PIB's and
    # ČHMÚ's stations keep every fingerprint, so a build carries their results
    use_inputs(monkeypatch, lambda key: get_dataset(key).provider in ("IMGW", "CHMU"))
    assert {provider: digests(provider) for provider in ("IMGW", "CHMU")} == {
        provider: now[provider] for provider in ("IMGW", "CHMU")
    }
    assert digests("SMHI") != now["SMHI"]

    # A dataset of the station's own provider does change its digests
    use_inputs(monkeypatch, lambda key: key != "pl.imgw.meteo_precip_daily")
    changed = {
        name for name, value in digests("IMGW").items() if value != now["IMGW"][name]
    }
    assert changed == DAILY_METEO
    assert digests("CHMU") == now["CHMU"]


@pytest.mark.parametrize("dataset", HYDRO)
def test_a_daily_hydro_series_gets_every_analysis_of_its_own_record(dataset):
    every = {item.id for item in analysis_definitions(kind="hydro")}

    found = planned("hydro", {dataset: {"H", "Q", "T"}})

    assert set(found) == every - CATALOG_THRESHOLDS - HALF_YEARS
    for item in found.values():
        # The station's own daily series, each file of it alone
        assert {keys for _, keys, _ in item.files} <= {(dataset,)}
        assert {derived for _, _, derived in item.files} <= {None}


@pytest.mark.parametrize("dataset", HYDRO)
def test_a_hydro_series_without_levels_gets_no_analysis_of_h(dataset):
    every = {item.id for item in analysis_definitions(kind="hydro")}
    applicable = every - CATALOG_THRESHOLDS - HALF_YEARS

    found = planned("hydro", {dataset: {"Q", "T"}})

    # SMHI's H is missing at most stations: the level analyses and the rating
    # curve (H and Q) are left out, every other one stays.
    assert set(found) == applicable - reads(applicable, "H")
    assert {"rating_curve", "water_level_zones.H", "characteristic.Q"} & set(found) == {
        "characteristic.Q"
    }


@pytest.mark.parametrize("dataset", METEO)
def test_a_daily_meteo_series_gets_every_meteo_analysis_read_alone(dataset):
    every = DAILY_METEO

    found = planned("meteo", {dataset: {"P", "Tmean", "Tmin", "Tmax", "snow_cover"}})

    assert set(found) == every
    for item in found.values():
        assert {keys for _, keys, _ in item.files} <= {(dataset,)}
    # Snow cover without fresh snow (IMGW-PIB's precipitation series alone has it)
    assert found["snow"].index == 1


# --------------------------------------------------------------------------
# A build of one SMHI station
# --------------------------------------------------------------------------


@pytest.fixture
def smhi_root(tmp_path, monkeypatch):
    """A data root with SMHI's daily hydro series of three fixture stations (Q, H, T)."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    use_fake_programs(monkeypatch)
    raw = init_store(tmp_path / "raw").root
    for code, parameter, name in (
        ("SMHI-H2357", "1", "hydroobs-p1-2357-corrected.csv"),
        ("SMHI-H1906", "3", "hydroobs-p3-1906-corrected.csv"),
        ("SMHI-H80057", "4", "hydroobs-p4-80057-corrected.csv"),
    ):
        store(raw, HYDRO_DAILY, code, parameter, fixture(name))
    data = tmp_path / "data"
    assert build_series(data, raw_root=raw, dataset=HYDRO[0]).status == "new"
    return data


def test_a_build_stores_smhis_analyses_in_its_slot_with_smhis_lines(smhi_root):
    (action,) = check_analyses(smhi_root).actions
    assert action.status == "missing"

    (report,) = build_analyses(smhi_root).providers

    assert (report.provider, report.status) == ("SMHI", "new")
    (version,) = (smhi_root / "analyses" / "versions" / "se.smhi").iterdir()
    meta = json.loads((version / "analyses.json.meta.json").read_text("utf-8"))
    lines = attribution("smhi")
    assert (meta["dataset"], meta["provider"], meta["country"]) == (
        "se.smhi.analyses",
        "SMHI",
        "SE",
    )
    assert (meta["license"]["id"], meta["license"]["attribution"]) == (
        "CC-BY-4.0",
        ". ".join(lines.attribution),
    )
    for code, variable in (
        ("SMHI-H2357", "Q"),
        ("SMHI-H1906", "H"),
        ("SMHI-H80057", "T"),
    ):
        summaries = list_analyses(root=smhi_root, station=code)
        stored = {summary.analysis for summary in summaries}
        expected = planned("hydro", {HYDRO[0]: {variable}})
        expected.pop("water_level_zones.H", None)  # withheld
        # Each analysis the series allows, but one whose number from another result
        # is missing from the fake's recorded answer (e.g. a summer maximum)
        assert stored <= set(expected)
        assert {
            name for name, item in expected.items() if not item.definition.depends_on
        } <= stored
        for summary in summaries:
            assert summary.provider == "SMHI"
            assert Attribution(summary.attribution, summary.terms_notice) == lines
    (action,) = check_analyses(smhi_root).actions
    assert action.status == "current"


def test_no_server_gives_the_analyses_of_a_private_source(
    smhi_root, tmp_path, monkeypatch
):
    station = "SMHI-H2357"
    build_analyses(smhi_root)
    (first, *_) = list_analyses(root=smhi_root, station=station)
    monkeypatch.setattr(settings, "root", smhi_root)
    one = {"station": station, "analysis": first.analysis}
    asked = [
        ("read", one),
        ("compute", one),
        ("export", {"station": station}),
        ("export", {"station": station, "analyses": first.analysis}),
    ]
    client = TestClient(app)
    config = tmp_path / "nogat.toml"
    turned_on = '[obserwator.instance.providers]\nSMHI = "visible"\n'
    config.write_text(turned_on, encoding="utf-8")

    def answers():
        served_instance.cache_clear()
        listed = client.get("/api/v1/analyses/list", params={"station": station})
        others = [client.get(f"/api/v1/analyses/{n}", params=p) for n, p in asked]
        assert listed.status_code == 200, listed.text
        return listed.json()["page"]["total"], others

    public = answers()
    config.write_text(
        f'{turned_on}[obserwator.capture]\n"{HYDRO_DAILY}" = "private"\n',
        encoding="utf-8",
    )
    private = answers()
    served_instance.cache_clear()

    assert public[0] > 0
    assert [answer.status_code for answer in public[1]] == [200] * 4
    assert private[0] == 0
    for answer in private[1]:
        assert (answer.status_code, answer.json()["details"]["reason"]) == (
            404,
            "private",
        )
    # The reader's own computer has them.
    assert list_analyses(root=smhi_root, station=station)
