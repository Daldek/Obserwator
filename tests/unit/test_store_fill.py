"""``store fill``: everything the settings allow, by the other commands (ADR-080)."""

import json
from pathlib import Path

import jsonschema
import pytest
from typer.testing import CliRunner

from obserwator.cli import main as cli_main
from obserwator.commands import validate_command
from obserwator.datasets import datasets, get_dataset
from obserwator.instance import load_instance
from obserwator.store.fill import _PACE, plan_fill, run_fill

SCHEMA = Path(__file__).parents[2] / "schemas" / "obserwator-fill-1.schema.json"
HOURLY = "pl.imgw.hydro_operational"
STATES = "pl.imgw.hydro_states_current"
ALL = "\n".join(
    f'{name} = "visible"'
    for name in ("IMGW", "CHMU", "PIG", "CAMELS", "CAMELSCHMU", "CMEMS")
)
MORE = '\nSMHI = "visible"\nSYKE = "visible"\nFMI = "visible"\n'


@pytest.fixture
def configure(tmp_path, monkeypatch):
    """Write ``nogat.toml`` and give the plan it makes; the journal in ``tmp_path``."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    path = tmp_path / "nogat.toml"
    monkeypatch.setenv("NOGAT_CONFIG", str(path))

    def plan(text="", **options):
        path.write_text(text, encoding="utf-8")
        return plan_fill(
            tmp_path / "raw", tmp_path / "data", instance=load_instance(), **options
        )

    return plan


def keys(plan, command):
    return [
        step.key.removeprefix(f"{command} ")
        for step in plan.steps
        if step.command == command
    ]


def given(step):
    """The options of a step as the catalog takes them."""
    names = {"--pace-min": "pace_minutes", "--dns-wait-min": "dns_wait_minutes"}
    pairs = zip(step.options[::2], step.options[1::2], strict=True)
    found = {
        names.get(name, name.removeprefix("--").replace("-", "_")): value
        for name, value in pairs
    }
    numbers = ("pace_minutes", "dns_wait_minutes", "workers")
    return {k: int(v) if k in numbers else v for k, v in found.items()}


@pytest.mark.parametrize("first_year", [None, 1995, 2026])
def test_every_step_is_a_call_its_command_takes(configure, first_year):
    plan = configure(
        f'[obserwator.instance]\ne_obs = "on"\n[obserwator.instance.providers]\n{ALL}{MORE}'
        f'[obserwator.capture]\n"{HOURLY}" = "public"\n"{STATES}" = "public"\n',
        first_year=first_year,
    )

    for step in plan.steps:
        options = given(step)
        if step.stations_of is not None:
            options["stations"] = "0-20000-0-11406"
        validate_command(step.command, options=options)
    built = set(keys(plan, "series build"))
    assert {"pl.imgw.hydro_subdaily", "eu.cmems.mooring_profiles"} <= built
    assert "pl.imgw.hydro_details" in keys(plan, "store sync")
    assert len({step.key for step in plan.steps}) == len(plan.steps)


def test_a_dataset_is_fetched_before_a_series_is_built_from_it(configure):
    plan = configure()

    seen = set()
    for step in plan.steps:
        name = step.key.rpartition(" ")[2]
        if step.command == "store sync":
            seen.add(name)
        if step.command == "series build":
            descriptor = get_dataset(name)
            assert seen & set(descriptor.inputs or (name,)), name
    assert plan.steps[-1].command == "analyses build"
    # Each from its own first year: one common to them all refuses the whole call.
    years = {
        step.key.rpartition(" ")[2]: given(step).get("years")
        for step in plan.steps
        if step.command == "store sync"
    }
    assert years["pl.imgw.hydro_daily"].startswith("1951-")
    assert years["pl.imgw.meteo_synop_daily"].startswith("1966-")


def test_what_the_settings_do_not_allow_is_left_out_and_named(configure):
    default = configure()
    off = configure(
        '[obserwator.instance.providers]\nCHMU = "off"\n'
        f'[obserwator.capture]\n"{HOURLY}" = "off"\n'
    )

    left = {item.what: item.reason for item in default.left_out}
    assert left[HOURLY] == "private"
    assert left["pl.imgw.hydro_details"] == "private"
    assert left["SMHI"] == "provider_off"
    assert left["pl.camels.forcing_eobs_daily"] == "restricted"
    fetched = keys(default, "store sync")
    assert not set(fetched) & set(left)
    assert "pl.imgw.hydro_telemetry" in fetched
    assert "pl.imgw.hydro_subdaily" in keys(default, "series build")
    assert {item.what: item.reason for item in off.left_out}[HOURLY] == "off"
    assert not any(key.startswith("cz.chmu.") for key in keys(off, "store sync"))


def test_a_failed_step_stops_no_other_and_the_run_is_partial(configure):
    plan = configure()
    ran = []

    def run(arguments, cancelled):
        ran.append(arguments)
        return {0: 1, 1: 10}.get(len(ran) - 1, 0)

    report = run_fill(plan, run=run)

    # ČHMÚ's daily meteorology names its stations, whose list was never stored here.
    statuses = {step.key: step.status for step in report.steps}
    assert statuses["store sync cz.chmu.meteo_daily"] == "failed"
    assert [step.status for step in report.steps[:3]] == ["failed", "partial", "ok"]
    assert report.status == "partial"
    assert len(ran) == len(plan.steps) - 1


def test_a_run_cut_short_goes_on_and_one_that_ended_begins_anew(configure):
    plan = configure('[obserwator.instance.providers]\nCHMU = "off"\n')
    ran = []

    def run(arguments, cancelled):
        ran.append(arguments)
        return 0

    cut = run_fill(plan, run=run, cancel=lambda: len(ran) == 4)
    first = len(ran)
    other_years = run_fill(plan, first_year=1995, run=lambda *_: 130)
    # That run was cut before a step of its own was done, so the first is still known.
    resumed = run_fill(plan, run=run)
    ended = len(ran)
    again = run_fill(plan, run=run)

    assert cut.status == "cancelled" and other_years.status == "cancelled"
    # The step running when the run was cut is run again.
    assert [step.status for step in resumed.steps].count("done") == first - 1
    assert resumed.resumed and resumed.status == "ok"
    assert ended - first == len(plan.steps) - (first - 1)
    assert not again.resumed and len(ran) - ended == len(plan.steps)


def test_the_plan_on_the_command_line_fetches_nothing(configure, tmp_path):
    configure()
    roots = ["--raw-root", str(tmp_path / "raw"), "--root", str(tmp_path / "data")]
    runner = CliRunner()

    shown = runner.invoke(
        cli_main.app, ["store", "fill", "--check", "--lang", "en", *roots]
    )
    document = runner.invoke(
        cli_main.app, ["store", "fill", "--check", "--json", *roots]
    )
    wrong = runner.invoke(cli_main.app, ["store", "fill", "--first-year", "12"])

    assert shown.exit_code == document.exit_code == 0, shown.output
    assert "store sync --datasets pl.imgw.hydro_daily --years 1951-" in shown.stdout
    assert "IMGW: 5.0 GB to download, up to 24 h" in shown.stdout
    result = json.loads(document.stdout)["result"]
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    for given_ in (result, *schema["examples"]):
        validator.validate(given_)
    assert {step["status"] for step in result["steps"]} == {"planned"}
    assert result["steps"][0]["call"].startswith("obserwator store sync --root ")
    assert {"provider": "PIG", "download_mb": None, "hours": None} in result[
        "estimates"
    ]
    assert wrong.exit_code == 2
    assert not (tmp_path / "raw").exists() and not (tmp_path / "data").exists()


def test_every_harvest_has_its_pace():
    from obserwator.datasets import providers

    harvested = set().union(*(item.adapter.harvested for item in providers()))
    assert set(_PACE) == harvested <= {item.key for item in datasets()}
