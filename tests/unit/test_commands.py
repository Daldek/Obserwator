"""Command catalog (ADR-002): validation, envelope, paging, checks."""

import functools
import importlib
import inspect
import shlex
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from obserwator import fetch, store
from obserwator.attribution import attribution
from obserwator.commands import (
    _PARAMETERS,
    check_command,
    data_commands,
    format_command,
    parse_command,
    run_command,
    validate_command,
)
from obserwator.datasets import archive_files, datasets
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorError,
    ObserwatorValidationError,
)
from obserwator.store.types import (
    CatalogReport,
    CommandCall,
    DownloadItem,
    DownloadReport,
    ImportReport,
    Notice,
    Page,
    PlanAction,
    PMaXTPStoreResult,
    SeriesReport,
    StorePlan,
    page_cursor,
)
from tests.contract.support import (
    H2023,
    H2024,
    NEW,
    V1,
    V3,
    FakeImgw,
    archive_bytes,
    stamps,
    use_fake_programs,
)
from tests.unit.test_store_catalog import sync_details, sync_sources

DAILY = "pl.imgw.hydro_daily"
SEMIANNUAL = "pl.imgw.hydro_semiannual"
RABA = "149190310"
ROOT = "/data/obserwator"
SPEC_COMMANDS = [
    "datasets list",
    "datasets files",
    "datasets download",
    "datasets providers",
    "variables list",
    "stations find",
    "stations read",
    "stations export",
    "stations build",
    "current read",
    "current hydro",
    "current meteo",
    "current synop",
    "current warnings",
    "current hydro-states",
    "current poll",
    "pmaxtp fetch",
    "pmaxtp url",
    "pmaxtp sync",
    "pmaxtp read",
    "store init",
    "store info",
    "store list",
    "store versions",
    "store sync",
    "store import",
    "store export",
    "series build",
    "series select",
    "series read",
    "series summary",
    "series export",
    "series hec",
    "series columns",
    "series subdaily",
    "series handoff",
    "profiles read",
    "analyses build",
    "analyses list",
    "analyses read",
    "analyses compute",
    "analyses export",
    "catchments build",
    "catchments list",
    "catchments read",
    "catchments export",
    "instance area",
    "commands list",
    "commands schema",
    "commands guide",
]
GROUPS = list(dict.fromkeys(name.split()[0] for name in SPEC_COMMANDS))
PUBLIC_MODULES = (
    "obserwator.instance",
    "obserwator.datasets",
    "obserwator.variables",
    "obserwator.fetch",
    "obserwator.current",
    "obserwator.stations",
    "obserwator.urls",
    "obserwator.store",
    "obserwator.commands",
    "obserwator.agent_guide",
    "obserwator.captures",
)
# Valid options of every command in their JSON form (keys, numbers, arrays).
VALID: dict[str, list[dict[str, object]]] = {
    "datasets list": [{}, {"kind": "hydro", "limit": 5, "cursor": "MQ"}],
    "datasets files": [
        {"dataset": DAILY, "years": [2020, "2022-2023"], "months": [1, 2]},
        {"dataset": SEMIANNUAL, "years": [2024], "params": ["H", "Q"]},
    ],
    "datasets download": [
        {
            "dataset": "pl.imgw.meteo_synop_monthly",
            "years": [1998],
            "output_dir": "/tmp/pobrane dane",
        },
        {"dataset": DAILY, "years": [2024], "root": ROOT, "force": True},
    ],
    "stations find": [
        {"kind": "hydro", "query": "raba", "limit": 20},
        {"source": "store", "root": ROOT},
    ],
    "stations read": [{"root": ROOT, "station": RABA}],
    "stations export": [
        {"root": ROOT},
        {
            "root": ROOT,
            "provider": "CHMU",
            "kind": "hydro",
            "series": False,
            "format": "csv",
            "output": "/tmp/stacje.csv",
            "force": True,
        },
    ],
    "variables list": [{}],
    "current read": [
        {"provider": "IMGW", "kind": "hydro", "station": RABA},
        {
            "provider": "CHMU",
            "kind": "meteo",
            "station": "0-20000-0-11406",
            "variables": ["Tair", "P"],
        },
        {"provider": "PIG", "kind": "groundwater"},
    ],
    "current hydro": [{"station": RABA}],
    "current meteo": [{}],
    "current synop": [{"station": "12375", "station_name": "Warszawa"}],
    "current warnings": [{"kind": "meteo"}],
    "current hydro-states": [{"main_only": True}],
    "current poll": [{}],
    "pmaxtp fetch": [{"latitude": 52.23, "longitude": 21.01, "method": "AMP"}],
    "pmaxtp url": [{"latitude": 49.0, "longitude": 24.5}],
    "pmaxtp sync": [{"root": ROOT, "latitude": 52.23, "longitude": 21.01}],
    "pmaxtp read": [
        {
            "root": ROOT,
            "ind_x": 751,
            "ind_y": 317,
            "version_path": "pmaxtp/versions/POT/751_317/v/cell.json",
        }
    ],
    "store init": [{"root": "/data/obserwator store"}],
    "store info": [{"root": ROOT}],
    "store list": [{"root": ROOT, "kind": "problem", "cursor": "MA"}],
    "store versions": [{"root": ROOT, "kind": "profiles", "cursor": "MA"}],
    "store sync": [
        {"root": ROOT, "plan": "/tmp/plan.json", "force": True},
        {
            "root": ROOT,
            "datasets": [DAILY, "pl.imgw.meteo_precip_daily"],
            "years": ["2023-2025"],
            "months": [1],
        },
        {"root": ROOT, "datasets": ["pl.imgw.hydro_stations", "cz.chmu.meteo_now"]},
        {"root": ROOT, "datasets": [DAILY], "years": [2024]},
        {"root": ROOT, "datasets": ["pl.imgw.hydro_now", "pl.imgw.meteo_stations"]},
    ],
    "stations build": [
        {"root": ROOT, "user_locations_file": "/tmp/moje położenia.csv"}
    ],
    "store import": [
        {
            "root": ROOT,
            "raw_root": "/data/obserwator-raw",
            "provider_file": "/etc/nogat/siec.toml",
        }
    ],
    "store export": [
        {
            "version_path": "archives/versions/a/codz_2024/v/codz_2024.zip",
            "root": ROOT,
            "format": "jsonl",
            "output": "/tmp/codz.jsonl",
            "force": True,
        }
    ],
    "series build": [
        {"root": ROOT, "dataset": DAILY},
        {"root": ROOT, "dataset": DAILY, "stations": [RABA], "years": ["2020-2024"]},
    ],
    "series select": [
        {
            "root": ROOT,
            "dataset": DAILY,
            "stations": [RABA, "150160180"],
            "variables": ["H"],
            "years": [2020, "2022-2023"],
            "year_type": "calendar",
        }
    ],
    "series read": [
        {
            "root": ROOT,
            "dataset": DAILY,
            "station": RABA,
            "variables": ["Q"],
            "start": "2024-01-01",
            "end": "2024-01-31",
            "limit": 10,
        },
        {
            "version_path": "/data/obserwator/series/versions/imgw_hydro_daily/v",
            "station": RABA,
        },
    ],
    "series summary": [
        {"root": ROOT, "dataset": DAILY, "stations": [RABA]},
        {
            "version_path": "series/versions/imgw_hydro_daily/v/series.json",
            "root": ROOT,
        },
    ],
    "series export": [
        {
            "root": ROOT,
            "dataset": SEMIANNUAL,
            "station": RABA,
            "year_type": "hydrological",
            "format": "csv",
            "output": "/tmp/eksport.csv",
            "force": True,
        },
        {"root": ROOT, "dataset": DAILY, "station": RABA, "format": "json"},
        {
            "version_path": "series/versions/imgw_hydro_daily/v",
            "root": ROOT,
            "station": RABA,
            "variables": ["Q", "H"],
            "format": "parquet",
            "output": "/tmp/raba.parquet",
        },
    ],
    "series hec": [
        {
            "root": ROOT,
            "dataset": DAILY,
            "station": RABA,
            "variables": ["H", "Q"],
            "program": "ras",
            "stage": "gauge",
        },
        {
            "version_path": "series/versions/imgw_hydro_subdaily/2024-09/v",
            "root": ROOT,
            "station": RABA,
            "variables": ["Q"],
            "program": "hms",
            "form": "dss",
            "tz": "UTC+01:00",
            "start": "2024-09-01",
            "end": "2024-09-30",
            "output": "/tmp/raba_hec.zip",
            "force": True,
        },
    ],
    "series columns": [
        {"dataset": DAILY, "station": RABA, "variables": ["H"], "year_type": "both"},
        {
            "dataset": DAILY,
            "start": "2024-01-01",
            "program": "ras",
            "form": "dss",
            "stage": "gauge",
        },
    ],
    "series subdaily": [
        {"root": ROOT, "station": RABA},
        {"root": ROOT, "station": RABA, "start": "2026-12-01"},
    ],
    "series handoff": [
        {
            "root": ROOT,
            "station": RABA,
            "variable": "H",
            "years": "1991-2020",
        },
        {
            "root": ROOT,
            "station": RABA,
            "resolution": "annual",
            "analysis": "flood_frequency.Q",
            "options": "first_year=1991;return_periods=10,100",
        },
    ],
    "analyses build": [
        {"root": ROOT, "stations": [RABA], "workers": 2},
        {"root": ROOT, "analyses": ["characteristic.Q", "mann_kendall.Q.max"]},
    ],
    "analyses list": [
        {"root": ROOT, "station": RABA},
        {"version_path": "analyses/versions/pl.imgw/v", "root": ROOT, "station": RABA},
    ],
    "analyses read": [
        {"root": ROOT, "station": "0-203-1-001000", "analysis": "characteristic.Q"}
    ],
    "analyses compute": [
        {"root": ROOT, "station": RABA, "analysis": "characteristic.Q"},
        {
            "root": ROOT,
            "station": RABA,
            "analysis": "flood_frequency.Q",
            "options": "first_year=1991;return_periods=10,100",
        },
    ],
    "analyses export": [
        {
            "root": ROOT,
            "station": RABA,
            "analyses": ["flood_frequency.Q", "low_flow.Q"],
            "format": "csv",
            "output": "/tmp/analizy.csv",
            "force": True,
        }
    ],
    "catchments build": [{"root": ROOT, "kartograf_root": "/data/kartograf"}],
    "catchments read": [{"root": ROOT, "station": "149180100"}],
    "catchments list": [
        {"root": ROOT},
        {
            "version_path": "catchments/versions/imgw_catchments/v",
            "root": ROOT,
            "stations": [RABA],
        },
    ],
    "catchments export": [
        {"root": ROOT, "station": RABA},
        {"root": ROOT, "format": "gpkg", "output": "/tmp/zlewnie.gpkg", "force": True},
    ],
    "instance area": [{}],
    "commands list": [{}, {"lang": "en"}],
    "commands schema": [{}, {"command": "stations find"}],
    "commands guide": [
        {},
        {"format": "llms", "lang": "en", "output": "/tmp/llms.txt", "force": True},
    ],
}
SAMPLES = [(command, options) for command, cases in VALID.items() for options in cases]
# Invalid options rejected by validate_command and command_schema alike, with the
# option reported in ``details.option``.
INVALID: dict[str, list[tuple[dict[str, object], str]]] = {
    "datasets list": [({"kind": "both"}, "kind"), ({"limit": 0}, "limit")],
    "datasets files": [
        ({"dataset": "pl.imgw.pmaxtp", "years": [2024]}, "dataset"),
        ({"dataset": DAILY, "years": [2024], "stations": ["01491"]}, "stations"),
        ({"dataset": DAILY, "years": [2024], "months": [13]}, "months"),
    ],
    "datasets download": [
        ({"dataset": DAILY, "years": [2024], "colour": "red"}, "colour")
    ],
    "stations find": [
        ({"query": "raba", "cursor": 3}, "cursor"),
        ({"source": "archive"}, "source"),
    ],
    "stations read": [
        ({"root": ROOT}, "station"),
        ({"root": ROOT, "station": "15 301"}, "station"),
    ],
    "stations export": [
        ({"root": ROOT, "format": "shapefile"}, "format"),
        ({"root": ROOT, "kind": "air"}, "kind"),
        ({"root": ROOT, "provider": "DWD"}, "provider"),
        ({"root": ROOT, "force": True}, "output"),
    ],
    "variables list": [({"provider": "IMGW"}, "provider")],
    "current read": [
        ({"provider": "CAMELS", "kind": "hydro"}, "provider"),
        ({"provider": "IMGW"}, "kind"),
        ({"provider": "IMGW", "kind": "air"}, "kind"),
    ],
    "current hydro": [({"station": "12345"}, "station")],
    "current meteo": [({"station": "abc"}, "station")],
    "current synop": [({"station": RABA}, "station")],
    "current warnings": [({"kind": "fire"}, "kind")],
    "current hydro-states": [({"main_only": "yes"}, "main_only")],
    "pmaxtp fetch": [
        ({"latitude": 1.0, "longitude": 21.0}, "latitude"),
        ({"latitude": 52.2}, "longitude"),
    ],
    "pmaxtp url": [
        ({"latitude": 52.2, "longitude": 30.0}, "longitude"),
        ({"latitude": 52.2, "longitude": 21.0, "method": "XYZ"}, "method"),
    ],
    "pmaxtp sync": [
        ({"root": ROOT, "latitude": 52.2, "longitude": 21.0, "ind_y": 1}, "ind_x")
    ],
    "pmaxtp read": [
        ({"root": ROOT, "ind_x": -1, "ind_y": 2}, "ind_x"),
        ({"root": ROOT, "ind_x": 1}, "ind_y"),
    ],
    "store info": [({"root": ROOT, "dataset": DAILY}, "dataset")],
    "store list": [({"root": ROOT, "kind": "everything"}, "kind")],
    "store versions": [({"root": ROOT, "kind": "problem"}, "kind")],
    "store sync": [
        ({"root": ROOT}, "plan"),
        (
            {"root": ROOT, "datasets": ["pl.imgw.hydro_phenomena"], "years": [2024]},
            "datasets",
        ),
        ({"root": ROOT, "datasets": [DAILY], "stations": ["01491"]}, "stations"),
        (
            {"root": ROOT, "plan": "/tmp/p.json", "datasets": [DAILY], "years": [2024]},
            "datasets",
        ),
    ],
    "store export": [
        ({"version_path": "/v", "format": "parquet"}, "format"),
        ({"root": ROOT}, "version_path"),
        ({"version_path": "/v", "force": True}, "output"),
    ],
    "series build": [
        ({"root": ROOT, "dataset": "pl.imgw.hydro_stations"}, "dataset"),
        ({"root": ROOT, "dataset": DAILY, "stations": ["01491"]}, "stations"),
        ({"root": ROOT, "dataset": DAILY, "years": "2024-2020"}, "years"),
    ],
    "series select": [
        ({"root": ROOT, "dataset": DAILY, "stations": ["01491"]}, "stations"),
        ({"root": ROOT, "dataset": DAILY}, "stations"),
    ],
    "series read": [
        (
            {"root": ROOT, "dataset": DAILY, "version_path": "/v", "station": RABA},
            "dataset",
        ),
        ({"station": RABA}, "version_path"),
        (
            {"root": ROOT, "dataset": DAILY, "station": RABA, "start": "2024-13-01"},
            "start",
        ),
    ],
    "series summary": [({"root": ROOT}, "version_path")],
    "series export": [
        (
            {"root": ROOT, "dataset": DAILY, "station": RABA, "format": "jsonl"},
            "format",
        ),
        ({"root": ROOT, "dataset": DAILY, "station": RABA, "force": True}, "output"),
    ],
    "series hec": [
        (
            {"root": ROOT, "dataset": DAILY, "station": RABA, "program": "ras"},
            "variables",
        ),
        (
            {
                "root": ROOT,
                "dataset": SEMIANNUAL,
                "station": RABA,
                "variables": ["Q"],
                "program": "ras",
            },
            "dataset",
        ),
        (
            {
                "root": ROOT,
                "dataset": DAILY,
                "station": RABA,
                "variables": ["Q"],
                "program": "mike",
            },
            "program",
        ),
    ],
    "series columns": [
        ({}, "dataset"),
        ({"dataset": DAILY, "variables": ["P"]}, "variables"),
        ({"dataset": SEMIANNUAL, "year_type": "calendar"}, "year_type"),
        ({"dataset": SEMIANNUAL, "program": "ras"}, "dataset"),
        ({"dataset": DAILY, "program": "hms"}, "variables"),
    ],
    "series subdaily": [
        ({"root": ROOT}, "station"),
        ({"root": ROOT, "station": RABA, "start": "1.12.2026"}, "start"),
    ],
    "series handoff": [
        ({"root": ROOT, "station": RABA, "variable": "T"}, "variable"),
        ({"root": ROOT, "station": RABA, "years": "1500"}, "years"),
        ({"root": ROOT, "station": RABA, "options": "x"}, "options"),
    ],
    "analyses build": [
        ({"root": ROOT, "workers": 0}, "workers"),
        ({"root": ROOT, "analyses": ["characteristic.X"]}, "analyses"),
    ],
    "analyses read": [
        ({"root": ROOT, "station": RABA, "analysis": "median.Q"}, "analysis"),
        ({"root": ROOT, "analysis": "characteristic.Q"}, "station"),
    ],
    "analyses compute": [
        ({"root": ROOT, "station": RABA, "analysis": "median.Q"}, "analysis"),
        (
            {
                "root": ROOT,
                "station": RABA,
                "analysis": "characteristic.Q",
                "options": "$(id)",
            },
            "options",
        ),
    ],
    "analyses export": [
        ({"root": ROOT, "station": RABA, "format": "xlsx"}, "format"),
        ({"root": ROOT, "station": RABA, "analyses": ["x"]}, "analyses"),
    ],
    "catchments read": [
        ({"root": ROOT}, "station"),
        ({"root": ROOT, "station": "149180100", "version_path": "x"}, "version_path"),
    ],
    # ČHMÚ's meteorological station has no catchment
    "catchments list": [({"root": ROOT, "stations": ["0-203-0-11518"]}, "stations")],
    "catchments export": [
        ({"root": ROOT, "format": "shp"}, "format"),
        ({"root": ROOT, "station": "15301"}, "station"),
    ],
    "instance area": [({"root": ROOT}, "root")],
    "commands list": [({"lang": "de"}, "lang")],
    "commands schema": [({"command": "store delete"}, "command")],
    "commands guide": [({"format": "html"}, "format"), ({"lang": "de"}, "lang")],
}
REJECTED = [
    (command, options, option)
    for command, cases in INVALID.items()
    for options, option in cases
]
FROZEN_AT = datetime(2026, 10, 20, 9, 0, tzinfo=UTC)


def returning(monkeypatch, module, name, value):
    """Replace a public function (keeping its signature) by one returning or raising."""
    original = getattr(module, name)

    @functools.wraps(original)
    def fake(*args, **kwargs):
        if isinstance(value, BaseException):
            raise value
        return value

    monkeypatch.setattr(module, name, fake)


@pytest.fixture
def imgw():
    with respx.mock(assert_all_called=False) as router:
        yield FakeImgw(router)


def test_every_command_calls_a_public_function_named_by_its_options():
    commands = data_commands()
    assert [command.name for command in commands] == SPEC_COMMANDS
    for command in commands:
        modules = [importlib.import_module(name) for name in PUBLIC_MODULES]
        found = [m for m in modules if callable(getattr(m, command.function, None))]
        assert found and not command.function.startswith("_"), command.name
        parameters = inspect.signature(getattr(found[0], command.function)).parameters
        names = [option.name for option in command.options]
        paged = {"limit", "cursor"} <= set(names)
        assert paged == (command.result == "list"), command.name
        passed = {_PARAMETERS.get(name, name) for name in names} - {"limit", "cursor"}
        if command.name == "series handoff":  # one period for two parameters
            passed = passed - {"years"} | {"first_year", "last_year"}
        assert passed <= set(parameters), command.name
        if command.check not in (None, "check_command"):
            assert any(callable(getattr(m, command.check, None)) for m in modules)


def test_each_option_name_has_one_type_and_each_short_alias_one_meaning():
    types, aliases = {}, {}
    for command in data_commands():
        for option in command.options:
            assert option.flag == "--" + option.name.replace("_", "-")
            types.setdefault(option.name, set()).add((option.type, option.items))
            for alias in option.aliases:
                aliases.setdefault(alias, set()).add(option.name)
    # `years` of a hand-off is one period, a text that may be open at an end.
    several = {name: found for name, found in types.items() if len(found) > 1}
    assert several == {"years": {("list", "year"), ("str", None)}}
    assert aliases == {"-o": {"output_dir"}}  # the one short flag of its own (AGI-3.10)


def test_parse_command_takes_a_text_or_its_words_with_or_without_obserwator():
    line = (
        "obserwator store sync --root '/data/obserwator store' --datasets pl.imgw.hydro_daily "
        "--years 2024 --check"
    )
    call = CommandCall(
        "store sync",
        {
            "root": "/data/obserwator store",
            "datasets": ["pl.imgw.hydro_daily"],
            "years": ["2024"],
        },
        {"check": True},
    )

    assert parse_command(line) == call
    assert parse_command(line.removeprefix("obserwator ")) == call
    assert parse_command(shlex.split(line)) == call


def test_parse_command_reads_json_and_lang_as_flags_of_a_run_unless_lang_is_an_option():
    assert parse_command("obserwator store info --root /s --json --lang=en") == (
        CommandCall("store info", {"root": "/s"}, {"json": True, "lang": "en"})
    )
    assert parse_command("obserwator commands list --lang pl --json") == (
        CommandCall("commands list", {"lang": "pl"}, {"json": True})
    )
    for line, option in (
        ("obserwator store info --json=yes", "json"),
        ("obserwator store info --lang", "lang"),
    ):
        with pytest.raises(ObserwatorValidationError) as error:
            parse_command(line)
        assert error.value.details["option"] == option


@pytest.mark.parametrize(
    ("line", "details"),
    [
        ("", {"allowed": GROUPS}),
        ("obserwator config show", {"allowed": GROUPS}),
        ("obserwator store --help", {}),
        ("obserwator store info --help", {"command": "store info"}),
        ("obserwator store info --schema", {"command": "store info"}),
        ("obserwator store info -- --root /data", {"command": "store info"}),
        ("obserwator store info --root '/data", {}),
    ],
)
def test_parse_command_refuses_a_line_that_is_no_call_of_the_catalog(line, details):
    with pytest.raises(ObserwatorValidationError) as error:
        parse_command(line)

    assert error.value.code == "validation_error"
    assert error.value.details == {"reason": "usage", **details}


def quoted(path):
    """Word of a path in a command line: absolute, so with a drive on Windows."""
    return shlex.quote(str(Path(path).absolute()))


def test_format_command_writes_the_run_flags_last_and_refuses_another_flag_of_a_run():
    plan = {"root": "/s", "plan": "/p.json"}
    words = f"--root {quoted('/s')} --plan {quoted('/p.json')}"

    assert format_command("store sync", options=plan, run={"check": True}) == (
        f"obserwator store sync {words} --check"
    )
    run = {"lang": "pl", "json": True, "check": True}
    assert format_command("store sync", options=plan, run=run) == (
        f"obserwator store sync {words} --check --json --lang pl"
    )
    assert format_command("store sync", options=plan, run={"check": False}) == (
        f"obserwator store sync {words}"
    )
    for command, options, run, option in (
        ("store sync", plan, {"force": True}, "force"),
        ("store sync", plan, {"check": "yes"}, "check"),
        ("store info", {"root": "/s"}, {"check": True}, "check"),
        ("store sync", plan, {"json": "yes"}, "json"),
        ("store sync", plan, {"lang": "de"}, "lang"),
        # The language of the description commands is their option, not a run flag.
        ("commands list", {}, {"lang": "pl"}, "lang"),
    ):
        with pytest.raises(ObserwatorValidationError) as error:
            format_command(command, options=options, run=run)
        assert error.value.details["option"] == option


def test_format_command_quotes_and_writes_bools_as_flags():
    words = f"--root {quoted('/s')} --no-series --output {quoted('/o.csv')}"
    assert (
        format_command("store info", options={"root": "/a b/s"})
        == f"obserwator store info --root {quoted('/a b/s')}"
    )
    # A default-true flag is written only when false, as its --no- form.
    assert (
        format_command(
            "stations export",
            options={"root": "/s", "output": "/o.csv", "series": True},
        )
        == f"obserwator stations export --root {quoted('/s')} --output {quoted('/o.csv')}"
    )
    assert format_command(
        "stations export", options={"root": "/s", "output": "/o.csv", "series": False}
    ) == (f"obserwator stations export {words}")
    assert format_command(
        "store sync", options={"root": "/s", "plan": "/p.json", "force": True}
    ) == (
        f"obserwator store sync --root {quoted('/s')} --force --plan {quoted('/p.json')}"
    )
    assert (
        format_command("current hydro-states", options={"main_only": "true"})
        == "obserwator current hydro-states --main-only"
    )


def test_validate_command_normalizes_aliases_numbers_dates_years_and_paths(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    assert validate_command(
        "datasets files",
        options={
            "dataset": "hydro/dobowe",
            "years": "2023,2021-2022",
            "months": ["2", 1],
        },
    ) == {"dataset": DAILY, "years": (2021, 2022, 2023), "months": (1, 2)}
    for years, expected in (
        (2024, (2024,)),
        ("2020-2023", (2020, 2021, 2022, 2023)),
        ("2020,2022", (2020, 2022)),
        ([2020, "2022-2023"], (2020, 2022, 2023)),
    ):
        options = {"root": "s", "datasets": "imgw_hydro_daily", "years": years}
        assert validate_command("store sync", options=options)["years"] == expected
    assert validate_command(
        "pmaxtp fetch", options={"latitude": " 52.23", "longitude": 21}
    ) == {"latitude": 52.23, "longitude": 21.0}
    # A bbox keeps its order and repeated corners, from texts or numbers.
    for bbox in ("16.5,51.3,17.9,51.7", ["16.5", 51.3, "17.9,51.7"]):
        assert validate_command("stations find", options={"bbox": bbox}) == {
            "bbox": (16.5, 51.3, 17.9, 51.7)
        }
    corner = validate_command("stations find", options={"bbox": "0,0,0,0"})
    assert corner["bbox"] == (0.0, 0.0, 0.0, 0.0)
    assert validate_command(
        "series read",
        options={
            "root": "store",
            "dataset": "hydro/dobowe",
            "station": RABA,
            "variables": "Q,H,Q",
            "start": "2024-01-01",
            "end": date(2024, 2, 1),
        },
    ) == {
        "root": tmp_path / "store",
        "dataset": DAILY,
        "station": RABA,
        "variables": ("Q", "H"),
        "start": date(2024, 1, 1),
        "end": date(2024, 2, 1),
    }
    exported = validate_command(
        "store export", options={"version_path": "archives/versions/x", "root": "store"}
    )
    assert (
        exported["version_path"] == tmp_path / "store" / "archives" / "versions" / "x"
    )
    stations = {"root": "s", "output": "o.csv"}
    assert validate_command(
        "stations export", options={**stations, "series": True}
    ) == {"root": tmp_path / "s", "output": tmp_path / "o.csv"}
    assert (
        validate_command("stations export", options={**stations, "series": "false"})[
            "series"
        ]
        is False
    )


@pytest.mark.parametrize(
    ("command", "options", "option"),
    [
        ("store delete", {"root": "/s"}, "command"),
        (
            "datasets files",
            {"dataset": "meteo/terminowe/opad", "years": 2024},
            "dataset",
        ),
        ("datasets files", {"dataset": DAILY, "years": 1900}, "years"),
        (
            "datasets download",
            {"dataset": DAILY, "years": 2024, "params": "H"},
            "params",
        ),
        (
            "store check",
            {"root": "/s", "datasets": DAILY, "years": "2024-2020"},
            "years",
        ),
        ("store sync", {"root": "/s", "plan": "p.json", "months": 1}, "months"),
        ("stations export", {"root": "/s", "series": "nie"}, "series"),
        ("store sync", {"root": "/s", "plan": "p.json", "series": False}, "series"),
        ("stations find", {"root": "/s"}, "root"),
        ("stations find", {"query": "   "}, "query"),
        ("stations find", {"bbox": "16.5,51.3,17.9"}, "bbox"),
        ("stations find", {"bbox": "17.9,51.3,16.5,51.7"}, "bbox"),
        ("stations find", {"bbox": "16.5,-91,17.9,51.7"}, "bbox"),
        ("stations find", {"bbox": "16.5,51.3,17.9,abc"}, "bbox"),
        ("pmaxtp fetch", {"latitude": "abc", "longitude": 21.0}, "latitude"),
        (
            "pmaxtp sync",
            {"root": "/s", "latitude": 52.2, "longitude": 13.9},
            "longitude",
        ),
        (
            "series select",
            {"root": "/s", "dataset": DAILY, "stations": RABA, "variables": "Tmax"},
            "variables",
        ),
        (
            "series select",
            {
                "root": "/s",
                "dataset": SEMIANNUAL,
                "stations": RABA,
                "year_type": "calendar",
            },
            "year_type",
        ),
        (
            "series read",
            {
                "root": "/s",
                "dataset": DAILY,
                "station": RABA,
                "start": "2024-02-01",
                "end": "2024-01-01",
            },
            "end",
        ),
        (
            "series read",
            {
                "root": "/s",
                "dataset": DAILY,
                "station": RABA,
                "start": "2024-01-01T00:00",
            },
            "start",
        ),
    ],
)
def test_validate_command_rejects_invalid_options_naming_the_option(
    command, options, option
):
    with pytest.raises(ObserwatorValidationError) as error:
        validate_command(command, options=options)
    assert error.value.code == "validation_error"
    assert error.value.details["option"] == option


def test_an_output_in_a_store_passes_validation_so_that_the_plan_can_list_the_conflict(
    fixture_raw_root,
):
    version = store.current_version(
        fixture_raw_root, slot="archive:pl.imgw.hydro_daily:2024/codz_2024.zip"
    ).version
    target = fixture_raw_root / "x.csv"

    options = validate_command(
        "store export", options={"version_path": version, "output": target}
    )
    plan = check_command("store export", options=options)

    assert options["output"] == target
    assert (plan.status, plan.result.actions[0].action) == ("ok", "conflict")
    assert plan.result.actions[0].reason == "output_in_store"
    with pytest.raises(ObserwatorError) as error:
        run_command("store export", options=options)
    assert (error.value.code, error.value.details["reason"]) == (
        "conflict",
        "output_in_store",
    )
    assert not target.exists()


def test_an_output_that_is_a_directory_is_rejected_offline(
    fixture_root, fixture_raw_root, tmp_path
):
    version = store.current_version(
        fixture_raw_root, slot="archive:pl.imgw.hydro_daily:2024/codz_2024.zip"
    ).version
    for command, options in (
        ("store export", {"version_path": version, "output": tmp_path}),
        (
            "series export",
            {
                "root": fixture_root,
                "dataset": DAILY,
                "station": RABA,
                "output": tmp_path,
            },
        ),
        ("commands guide", {"output": tmp_path}),
    ):
        with pytest.raises(ObserwatorValidationError) as error:
            validate_command(command, options=options)
        assert error.value.details["option"] == "output"


def test_list_commands_page_after_counting_the_function_items(fixture_raw_root):
    every = tuple(store.iter_store(fixture_raw_root))
    assert len(every) > 3

    def scan(**paging):
        return run_command("store list", options={"root": fixture_raw_root, **paging})

    first = scan(limit=2, cursor=page_cursor(1))
    assert first.result == every[1:3]
    assert first.page == Page(len(every), page_cursor(3), True)
    rest = scan(cursor=page_cursor(1))
    assert (rest.result, rest.page) == (every[1:], Page(len(every), None, False))
    past = scan(cursor=page_cursor(len(every) + 5))
    assert (past.result, past.page) == ((), Page(len(every), None, False))
    meteo = datasets(kind="meteo")
    page = run_command("datasets list", options={"kind": "meteo", "limit": 2})
    assert page.result == meteo[:2]
    assert page.page == Page(len(meteo), page_cursor(2), len(meteo) > 2)
    with pytest.raises(ObserwatorValidationError) as error:
        scan(limit=0)
    assert error.value.details["option"] == "limit"


def test_following_next_cursor_walks_every_item_once(fixture_root):
    every = tuple(store.iter_store(fixture_root))
    assert len(every) > 4
    options = {"root": fixture_root, "limit": 2}
    walked, pages = [], []
    while True:
        result = run_command("store list", options=options)
        assert result.page is not None and result.page.total == len(every)
        walked.extend(result.result)
        pages.append(result.page)
        if result.page.next_cursor is None:
            break
        assert result.page.truncated
        options = {**options, "cursor": result.page.next_cursor}
    assert tuple(walked) == every
    assert len(pages) == -(-len(every) // 2)
    assert (pages[-1].truncated, pages[-1].next_cursor) == (False, None)


@pytest.mark.parametrize("cursor", ["!!", "MDM", " ", "YQ"])
def test_a_cursor_no_page_gave_is_refused(cursor):
    with pytest.raises(ObserwatorValidationError) as error:
        validate_command("store list", options={"root": ROOT, "cursor": cursor})
    assert error.value.details["option"] == "cursor"


def test_store_sync_envelope_keeps_distinct_notices_while_hooks_get_all(tmp_path, imgw):
    root = tmp_path / "store"
    store.init_store(root)
    imgw.publish(H2023, V1, archive_bytes(H2023))
    imgw.publish(H2024, V3, NEW)
    progress, notices = [], []
    result = run_command(
        "store sync",
        options={"root": root, "datasets": "hydro/dobowe", "years": "2023-2024"},
        on_progress=progress.append,
        on_notice=notices.append,
        cancel=lambda: False,
    )
    assert (result.command, result.check, result.status) == ("store sync", False, "ok")
    assert [item.status for item in result.result.items] == ["new", "new"]
    assert len(notices) > len(result.notices)
    assert result.notices == tuple(dict.fromkeys(notices))
    assert "license_terms" in {notice.code for notice in result.notices}


@pytest.mark.parametrize(
    ("failing", "status"), [((H2024,), "partial"), ((H2023, H2024), "failed")]
)
def test_store_sync_with_failed_items_is_partial_or_failed(
    tmp_path, imgw, failing, status
):
    root = tmp_path / "store"
    store.init_store(root)
    imgw.publish(H2023, V1, archive_bytes(H2023))
    imgw.publish(H2024, V3, NEW)
    for archive in failing:
        imgw.router.get(archive.url).mock(return_value=httpx.Response(500))
    result = run_command(
        "store sync",
        options={"root": root, "datasets": DAILY, "years": [2023, 2024]},
    )
    assert result.status == status
    assert sum(item.status == "failed" for item in result.result.items) == len(failing)


def test_cancelled_sync_report_gives_a_cancelled_envelope(tmp_path, imgw):
    root = tmp_path / "store"
    store.init_store(root)
    imgw.publish(H2024, V3, NEW)
    result = run_command(
        "store sync",
        options={"root": root, "datasets": DAILY, "years": 2024},
        cancel=lambda: True,
    )
    assert result.status == "cancelled" and result.result.cancelled


def _download(*statuses, cancelled=False):
    items = tuple(
        DownloadItem(f"archive:{DAILY}:2024/{n}.zip", "https://x", s, None, None, None)
        for n, s in enumerate(statuses)
    )
    return DownloadReport("plain", Path("/o"), None, items, (), cancelled)


def _plan(*statuses):
    actions = tuple(PlanAction("store check", s, "") for s in statuses)
    return StorePlan("obserwator-plan/1", Path("/s"), FROZEN_AT, (), {}, actions)


ARCHIVES = {"dataset": DAILY, "years": 2024}
STATUS_CASES = [
    (
        "datasets download",
        ARCHIVES,
        fetch,
        "download_archives",
        _download("downloaded", "failed"),
        "partial",
    ),
    (
        "datasets download",
        ARCHIVES,
        fetch,
        "download_archives",
        _download("failed", "failed"),
        "failed",
    ),
    (
        "datasets download",
        ARCHIVES,
        fetch,
        "download_archives",
        _download("downloaded", "cancelled", cancelled=True),
        "cancelled",
    ),
    (
        "store check",
        {"root": "/s", "datasets": DAILY, "years": 2024},
        store,
        "check_store",
        _plan("current", "check_failed"),
        "partial",
    ),
    (
        "store check",
        {"root": "/s", "datasets": DAILY, "years": 2024},
        store,
        "check_store",
        _plan("missing", "newer"),
        "ok",
    ),
    (
        "series build",
        {"root": "/s", "dataset": DAILY},
        store,
        "build_series",
        SeriesReport("failed", None, 0, (), ("x",)),
        "failed",
    ),
    (
        "series build",
        {"root": "/s", "dataset": DAILY},
        store,
        "build_series",
        SeriesReport("cancelled", None, 0, (), ()),
        "cancelled",
    ),
    (
        "series build",
        {"root": "/s", "dataset": DAILY},
        store,
        "build_series",
        SeriesReport("unchanged", Path("/s/v"), 1, (), ()),
        "ok",
    ),
    (
        "stations build",
        {"root": "/s"},
        store,
        "build_catalog",
        CatalogReport("failed", None, 0, 0, 0, ("x",)),
        "failed",
    ),
    (
        "store import",
        {"root": "/s", "provider_file": "/etc/nogat/siec.toml"},
        store,
        "import_files",
        # A series is built, the catalog after it fails (no provider file is
        # configured here, so the report keeps no file and carries no line).
        ImportReport(
            "SIEC",
            (),
            (SeriesReport("new", Path("/s/v"), 1, (), ()),),
            CatalogReport("failed", None, 0, 0, 0, ("x",), "SIEC"),
            False,
        ),
        "partial",
    ),
    (
        "store import",
        {"root": "/s", "provider_file": "/etc/nogat/siec.toml"},
        store,
        "import_files",
        ImportReport("SIEC", (), (), None, True),
        "cancelled",
    ),
    (
        "pmaxtp sync",
        {"root": "/s", "latitude": 52.2, "longitude": 21.0},
        store,
        "sync_pmaxtp",
        PMaXTPStoreResult("cancelled", None, None, None, None),
        "cancelled",
    ),
]


@pytest.mark.parametrize(
    ("command", "options", "module", "function", "report", "status"), STATUS_CASES
)
def test_run_command_status_follows_the_report(
    monkeypatch, command, options, module, function, report, status
):
    returning(monkeypatch, module, function, report)
    result = run_command(command, options=options)
    assert (result.status, result.result) == (status, report)


def test_cancelled_error_gives_cancelled_envelope_with_notices_before_it(monkeypatch):
    notice = Notice("info", "license_terms", "Źródło: IMGW-PIB")
    original = store.export_series

    @functools.wraps(original)
    def export(*args, on_notice=None, **kwargs):
        on_notice(notice)
        on_notice(notice)
        raise ObserwatorCancelledError("The export was cancelled")

    monkeypatch.setattr(store, "export_series", export)
    seen = []
    result = run_command(
        "series export",
        options={"root": "/s", "dataset": DAILY, "station": RABA},
        on_notice=seen.append,
    )
    assert (result.status, result.result, result.notices) == (
        "cancelled",
        None,
        (notice,),
    )
    assert seen == [notice, notice]


def test_check_command_of_every_command_fetches_no_content_and_writes_nothing(
    tmp_path, fixture_root, fixture_raw_root, monkeypatch, kartograf_root
):
    root, raw = tmp_path / "data", tmp_path / "raw"
    shutil.copytree(fixture_root, root)
    shutil.copytree(fixture_raw_root, raw)
    use_fake_programs(monkeypatch)
    store.build_analyses(root)  # the analyses the reading commands plan to read
    # The catchments the reading commands plan to read, from Kartograf's fixture.
    store.build_catchments(root, kartograf_root=kartograf_root)
    version = store.current_version(
        raw, slot="archive:pl.imgw.hydro_daily:2024/codz_2024.zip"
    ).version
    point = {"latitude": 52.23, "longitude": 21.01}
    options = {
        "datasets list": {"kind": "hydro"},
        "datasets files": {"dataset": DAILY, "years": 2024},
        "datasets download": {
            "dataset": DAILY,
            "years": 2024,
            "output_dir": tmp_path / "out",
        },
        "datasets providers": {},
        "variables list": {},
        "stations find": {"source": "store", "root": root},
        "stations read": {"root": root, "station": RABA},
        "stations export": {"root": root, "output": tmp_path / "stations.geojson"},
        "stations build": {"root": root, "raw_root": raw},
        "current read": {"provider": "PIG", "kind": "groundwater"},
        "current hydro": {},
        "current meteo": {"station": RABA},
        "current synop": {"station": "12375"},
        "current warnings": {},
        "current hydro-states": {"main_only": True},
        "current poll": {},
        "pmaxtp fetch": point,
        "pmaxtp url": point,
        "pmaxtp sync": {"root": raw, **point},
        "pmaxtp read": {"root": raw, "ind_x": 751, "ind_y": 317},
        "store init": {"root": tmp_path / "new", "kind": "data"},
        "store info": {"root": root},
        "store list": {"root": root, "limit": 1},
        "store versions": {"root": root, "limit": 1},
        "store sync": {"root": raw, "datasets": DAILY, "years": 2024},
        "store import": {
            "root": root,
            "raw_root": raw,
            "provider_file": tmp_path / "siec.toml",
        },
        "store export": {"version_path": version, "output": tmp_path / "archive.csv"},
        "series build": {"root": root, "raw_root": raw, "dataset": DAILY},
        "series select": {"root": root, "dataset": DAILY, "stations": RABA},
        "series read": {"root": root, "dataset": DAILY, "station": RABA},
        "series summary": {"root": root, "dataset": DAILY},
        "series export": {
            "root": root,
            "dataset": DAILY,
            "station": RABA,
            "output": tmp_path / "series.csv",
        },
        "series hec": {
            "root": root,
            "dataset": DAILY,
            "station": RABA,
            "variables": ["H", "Q"],
            "program": "ras",
            "form": "dss",
            "output": tmp_path / "hec.zip",
        },
        "series columns": {"dataset": DAILY},
        "series subdaily": {"root": root, "station": RABA},
        "series handoff": {"root": root, "station": RABA},
        "profiles read": {
            "root": root,
            "dataset": "eu.cmems.mooring_profiles",
            "station": "CMEMS-DrogdenCU",
        },
        "analyses build": {
            "root": root,
            "analyses": ["characteristic.Q"],
            "workers": 2,
        },
        "analyses list": {"root": root, "station": RABA},
        "analyses read": {
            "root": root,
            "station": RABA,
            "analysis": "characteristic.Q",
        },
        "analyses compute": {
            "root": root,
            "station": RABA,
            "analysis": "characteristic.Q",
            "options": "first_year=2024",
        },
        "analyses export": {
            "root": root,
            "station": RABA,
            "format": "csv",
            "output": tmp_path / "analyses.csv",
        },
        "catchments build": {"root": root, "kartograf_root": kartograf_root},
        "catchments list": {"root": root, "stations": "149180100"},
        "catchments read": {"root": root, "station": RABA},
        "catchments export": {
            "root": root,
            "station": "149180100",
            "format": "gpkg",
            "output": tmp_path / "catchment.gpkg",
        },
        "instance area": {},
        "commands list": {"lang": "en"},
        "commands schema": {"command": "store sync"},
        "commands guide": {"format": "llms", "output": tmp_path / "llms.txt"},
    }
    assert list(options) == SPEC_COMMANDS
    untouched = stamps(tmp_path)
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as router:
        imgw = FakeImgw(router)
        imgw.publish(H2024, V3, NEW)
        imgw.publish_catalog_sources()
        for command, values in options.items():
            if command == "store import":
                # nogat.toml lists no provider file here: refused before any read.
                with pytest.raises(ObserwatorValidationError) as refused:
                    check_command(command, options=values)
                assert refused.value.details == {
                    "option": "provider_file",
                    "value": str(tmp_path / "siec.toml"),
                    "reason": "not_listed",
                }
                continue
            result = check_command(command, options=values)
            assert (result.command, result.check, result.status) == (
                command,
                True,
                "ok",
            ), result.result
            assert isinstance(result.result, StorePlan)
        assert imgw.downloads() == []
    assert stamps(tmp_path) == untouched


def test_check_of_datasets_download_plans_each_target_as_write_replace_or_conflict(
    tmp_path,
):
    output = tmp_path / "out"
    files = archive_files(SEMIANNUAL, years=2024, params="H,Q")
    existing = output.joinpath(*files[0].server_path.split("/"))
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"PK")
    options = {
        "dataset": SEMIANNUAL,
        "years": 2024,
        "params": "H,Q",
        "output_dir": output,
    }

    def target(file):
        return output.joinpath(*file.server_path.split("/"))

    refused = check_command("datasets download", options=options)
    forced = check_command("datasets download", options={**options, "force": True})

    # A conflict is an entry of the plan, not a failure of it (DEV-19.10).
    assert (refused.status, refused.result.root) == ("ok", output)
    assert [
        (action.action, action.path, action.reason, action.status)
        for action in refused.result.actions
    ] == [
        ("conflict", target(files[0]), "output_exists", "unverifiable"),
        ("write", target(files[1]), None, "missing"),
        # the lines of the files merge into the directory's file (ADR-012 D5)
        ("write", output / "ATTRIBUTION.txt", None, "missing"),
    ]
    assert refused.result.actions[0].detail == (
        f"{target(files[0])} exists, so {files[0].url} is not written; "
        "--force replaces it"
    )
    assert refused.result.actions[1].detail == (
        f"Write {files[1].url} to {target(files[1])}"
    )
    assert [(a.action, a.status) for a in forced.result.actions] == [
        ("replace", "unverifiable"),
        ("write", "missing"),
        ("write", "missing"),
    ]
    document = refused.to_json()["result"]["actions"]
    assert document[0]["action"] == "conflict"
    assert document[0]["path"] == str(target(files[0]))
    assert document[0]["reason"] == "output_exists"
    assert not (output / ".obserwator-incoming").exists()


def test_check_of_an_export_plans_its_file_as_write_replace_or_conflict(
    tmp_path, fixture_root, fixture_raw_root
):
    version = store.current_version(
        fixture_raw_root, slot="archive:pl.imgw.hydro_daily:2024/codz_2024.zip"
    ).version
    new, existing, inside = (
        tmp_path / "new.csv",
        tmp_path / "old.csv",
        fixture_raw_root / "x.csv",
    )
    existing.write_text("old", encoding="utf-8")

    def plan(output, **more):
        options = {"version_path": version, "output": output, **more}
        outcome = check_command("store export", options=options)
        assert outcome.status == "ok"
        return [(a.action, a.reason, a.status, a.path) for a in outcome.result.actions]

    beside = ("write", None, "missing", tmp_path / "PROVENANCE.json")
    assert plan(new) == [("write", None, "missing", new), beside]
    assert plan(existing) == [
        ("conflict", "output_exists", "unverifiable", existing),
        beside,
    ]
    assert plan(existing, force=True) == [
        ("replace", None, "unverifiable", existing),
        beside,
    ]
    assert plan(inside)[0] == ("conflict", "output_in_store", "unverifiable", inside)
    assert plan(new, format="jsonl") == [("write", None, "missing", new)]
    detail = (
        check_command("store export", options={"version_path": version, "output": new})
        .result.actions[0]
        .detail
    )
    assert detail == f"Write the export of the records of {version} (csv) to {new}"
    series = check_command(
        "series export",
        options={
            "root": fixture_root,
            "dataset": DAILY,
            "station": RABA,
            "output": new,
        },
    )
    assert [(a.action, a.path) for a in series.result.actions] == [
        ("write", new),
        ("write", tmp_path / "PROVENANCE.json"),
    ]
    assert existing.read_text(encoding="utf-8") == "old"
    assert not new.exists() and not inside.exists()
    assert not (tmp_path / ".obserwator-incoming").exists()


def test_check_of_datasets_download_into_the_store_says_what_it_holds(
    tmp_path, fixture_raw_root
):
    held = check_command(
        "datasets download",
        options={"dataset": DAILY, "years": 2024, "root": fixture_raw_root},
    )
    fresh = check_command(
        "datasets download",
        options={"dataset": DAILY, "years": 2024, "root": tmp_path / "new"},
    )

    assert [(a.status, a.action) for a in held.result.actions] == [
        ("unverifiable", None)
    ]
    assert [(a.status, a.action) for a in fresh.result.actions] == [("missing", None)]
    assert not (tmp_path / "new").exists()


def test_check_of_store_sync_with_a_plan_returns_it_for_the_same_store(
    tmp_path, fixture_raw_root
):
    saved = StorePlan("obserwator-plan/1", fixture_raw_root, FROZEN_AT, (), {}).to_json(
        tmp_path / "plan.json"
    )
    plan = check_command(
        "store sync", options={"root": fixture_raw_root, "plan": saved}
    ).result
    assert plan == StorePlan.from_json(saved)
    with pytest.raises(ObserwatorValidationError) as error:
        check_command("store sync", options={"root": tmp_path, "plan": saved})
    assert error.value.details["option"] == "plan"


def test_store_catalog_envelope_has_the_lines_of_hydro_imgw_pl_with_station_details(
    tmp_path, isolated_reference_dir
):
    raw = store.init_store(tmp_path / "raw")
    data = store.init_store(tmp_path / "data", kind="data")
    options = {"root": data.root, "raw_root": raw.root}
    with respx.mock(assert_all_called=False) as router:
        sync_sources(raw, router)
        plain = run_command("stations build", options=options)
        sync_details(raw, router)
        detailed = run_command("stations build", options=options)
    # No location of the static file here: only the details add RH.
    without = attribution("imgw", "gugik")
    lines = without | attribution("imgw_hydro")
    assert (plain.status, detailed.status) == ("ok", "ok")
    assert (plain.attribution, plain.terms_notice) == (
        without.attribution,
        without.terms_notice,
    )
    assert (detailed.attribution, detailed.terms_notice) == (
        lines.attribution,
        lines.terms_notice,
    )
