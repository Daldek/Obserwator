"""Contract of the exports' files (ADR-014, ADR-037, Nogat DEV-19.21).

Parquet is one file in Python, CLI, MCP and REST: Python, ``obserwator`` and the stdio
MCP server write the same bytes with ``output``, REST answers them as an attachment;
without ``output`` the call is the same ``validation_error`` in every interface, MCP over
HTTP included. A GeoPackage of catchments is one file alike in Python, the CLI and REST.
REST names an attachment as the GUI names the same file.
"""

import importlib.util
import json
from typing import Any, Literal

import anyio
import pytest

from obserwator import ObserwatorValidationError, run_command
from obserwator._file_names import table_file_name
from obserwator.store import current_version
from tests.contract.support import ANYWHERE, BEZ_Q, DAILY, RABA, SKOCZOW

MCP = importlib.util.find_spec("mcp") is not None
METEO, STATION = "cz.chmu.meteo_daily", "0-203-0-90001"
REFUSAL = {"option": "output", "reason": "output_required"}


def options(root, **extra) -> dict[str, Any]:
    return {
        "root": str(root),
        "dataset": METEO,
        "station": STATION,
        "format": "parquet",
        **extra,
    }


def mcp_call(
    arguments: dict[str, Any], *, mode: Literal["read", "write", "http"] = "write"
) -> Any:
    """``obserwator_series_export`` of a fresh MCP server (stdio modes or ``http``)."""
    if mode == "http":
        from obserwator.mcp._calls import call_tool
        from obserwator.mcp._tools import catalog_tools

        tool = catalog_tools(mode="http")["obserwator_series_export"]

        async def report(*_: object) -> None:
            return None

        return anyio.run(lambda: call_tool(tool, arguments, report=report))
    from mcp import Client

    from obserwator.mcp.server import create_server

    async def ask() -> Any:
        async with Client(create_server(mode=mode, allow_dirs=ANYWHERE)) as client:
            return await client.call_tool("obserwator_series_export", arguments)

    return anyio.run(ask)


def test_parquet_is_one_file_in_python_cli_mcp_and_a_rest_attachment(
    fixture_root, tmp_path, cli, rest, server, monkeypatch
):
    python = run_command(
        "series export", options=options(fixture_root, output=tmp_path / "p")
    )
    data = (tmp_path / "p").read_bytes()
    printed = cli(
        "series",
        "export",
        *[
            word
            for name, value in options(fixture_root, output=tmp_path / "c").items()
            for word in (f"--{name}", str(value))
        ],
        "--json",
    )
    monkeypatch.setattr(server, "root", fixture_root)
    answered = rest.get(
        "/api/v1/series/export",
        params={"dataset": METEO, "station": STATION, "format": "parquet"},
    )

    assert printed.exit_code == 0, printed.output
    assert (tmp_path / "c").read_bytes() == data
    if MCP:
        result = mcp_call(
            {**options(fixture_root, output=str(tmp_path / "m")), "check": False}
        )
        assert result.is_error is False, result.content[0].text
        assert (tmp_path / "m").read_bytes() == data
    assert answered.status_code == 200, answered.text
    assert answered.content == data
    assert answered.headers["content-type"] == "application/vnd.apache.parquet"
    assert answered.headers["content-disposition"] == (
        f'attachment; filename="obserwator_series_{METEO}_{STATION}.parquet"'
    )
    assert answered.headers["x-obserwator-status"] == python.status == "ok"
    assert json.loads(answered.headers["x-obserwator-attribution"]) == list(
        python.attribution
    )
    assert not list(tmp_path.glob("**/.obserwator-incoming"))


def test_a_geopackage_of_catchments_is_one_file_in_python_cli_and_a_rest_attachment(
    served, served_root, tmp_path, cli, rest
):
    given = {"root": served_root, "station": SKOCZOW, "format": "gpkg"}
    python = run_command(
        "catchments export", options={**given, "output": tmp_path / "p.gpkg"}
    )
    data = (tmp_path / "p.gpkg").read_bytes()
    printed = cli(
        "catchments",
        "export",
        *[
            word
            for name, value in {**given, "output": tmp_path / "c.gpkg"}.items()
            for word in (f"--{name}", str(value))
        ],
        "--json",
    )
    answered = rest.get(
        "/api/v1/catchments/export", params={"station": SKOCZOW, "format": "gpkg"}
    )

    assert data.startswith(b"SQLite format 3\x00")
    assert printed.exit_code == 0, printed.output
    assert (tmp_path / "c.gpkg").read_bytes() == data
    assert answered.status_code == 200, answered.text
    assert answered.content == data
    assert answered.headers["content-type"] == "application/geopackage+sqlite3"
    assert answered.headers["content-disposition"] == (
        f'attachment; filename="obserwator_catchment_{SKOCZOW}.gpkg"'
    )
    assert json.loads(answered.headers["x-obserwator-attribution"]) == list(
        python.attribution
    )


def test_parquet_without_output_is_one_validation_error_everywhere(fixture_root, cli):
    with pytest.raises(ObserwatorValidationError) as python:
        run_command("series export", options=options(fixture_root))
    printed = cli(
        "series",
        "export",
        *[
            word
            for name, value in options(fixture_root).items()
            for word in (f"--{name}", value)
        ],
        "--json",
    )

    assert python.value.details == REFUSAL
    line = json.loads(printed.stderr.splitlines()[-1])
    assert (printed.exit_code, line["code"], line["details"]) == (
        2,
        "validation_error",
        REFUSAL,
    )
    if MCP:
        for mode, given in (
            ("read", options(fixture_root)),
            ("http", options(fixture_root)),
        ):
            if mode == "http":
                del given["root"]  # the server's root over HTTP
            result = mcp_call(given, mode=mode)
            assert result.is_error is True
            document = result.structured_content
            assert (document["code"], document["details"]) == (
                "validation_error",
                REFUSAL,
            )


SERIES_VERSION = object()  # the query's version: the served root's hydro_daily series


@pytest.mark.parametrize(
    ("command", "query", "name"),
    [
        (
            "series export",
            {"dataset": DAILY, "station": RABA},
            f"obserwator_series_{DAILY}_{RABA}.csv",
        ),
        (
            "series export",
            {"dataset": "imgw_hydro_daily", "station": RABA, "format": "json"},
            f"obserwator_series_{DAILY}_{RABA}.json",
        ),
        (
            "series export",
            {"version_path": SERIES_VERSION, "station": RABA},
            f"obserwator_series_{DAILY}_{RABA}.csv",
        ),
        ("stations export", {}, "obserwator_stations.geojson"),
        (
            "stations export",
            {"provider": "IMGW", "kind": "hydro", "format": "csv"},
            "obserwator_stations_imgw_hydro.csv",
        ),
        (
            "stations export",
            {"provider": "CHMU"},
            "obserwator_stations_chmu.geojson",
        ),
        (
            "stations export",
            {"kind": "meteo", "format": "csv"},
            "obserwator_stations_meteo.csv",
        ),
        ("analyses export", {"station": BEZ_Q}, f"obserwator_analyses_{BEZ_Q}.json"),
        (
            "analyses export",
            {"station": RABA, "format": "csv"},
            f"obserwator_analyses_{RABA}.csv",
        ),
        (
            "catchments export",
            {"station": SKOCZOW},
            f"obserwator_catchment_{SKOCZOW}.geojson",
        ),
        ("catchments export", {"format": "gpkg"}, "obserwator_catchments.gpkg"),
    ],
)
def test_rest_names_an_attachment_by_its_tool_content_and_qualifiers(
    rest, served, served_root, command, query, name
):
    if query.get("version_path") is SERIES_VERSION:
        entry = current_version(served_root, slot=f"series:{DAILY}")
        query = {
            **query,
            "version_path": entry.version.relative_to(served_root).as_posix(),
        }

    answered = rest.get(f"/api/v1/{command.replace(' ', '/')}", params=query)

    assert answered.status_code == 200, answered.text
    assert answered.headers["content-disposition"] == f'attachment; filename="{name}"'


@pytest.mark.parametrize(
    ("station", "table", "name"),
    [
        ("350150500", "snow-winters", "obserwator_table_350150500_snow-winters.csv"),
        (
            "149180010",
            "characteristic-Q-winter",
            "obserwator_table_149180010_characteristic-Q-winter.csv",
        ),
        (
            STATION,
            "data-pl.imgw.hydro_semiannual-H-annual",
            f"obserwator_table_{STATION}_data-pl.imgw.hydro_semiannual-H-annual.csv",
        ),
    ],
)
def test_a_table_of_the_station_panel_is_named_as_every_other_file(
    station, table, name
):
    # DEV-19.21: obserwator_<content>_<qualifiers>.<extension>, the content "table",
    # the station's code and the table's id as they are
    assert table_file_name(station, table, "csv") == name
