"""
Contract of ``series hec`` (ADR-045): Python = CLI = REST = MCP.

A table is the same envelope in every interface. A HEC-DSS file is one ZIP in Python,
``obserwator`` and the stdio MCP server with ``output`` and a REST attachment; the DSS
file holds the time it was written, so the ZIPs are compared by their member names,
the bytes of ``ATTRIBUTION.txt`` and the DSS records read back with HEC's ``hecdss``.
MCP over HTTP has no ``output``: the form is its ``validation_error`` there. The roots
are those of ``tests/unit/test_hec.py``: Raba Górna's crafted September 2024.
"""

import importlib.util
from datetime import datetime
from pathlib import Path
from typing import Any

import anyio
import pytest

from obserwator import run_command
from obserwator.datasets import get_dataset
from tests.contract.support import (
    ANYWHERE,
    canonical,
    cli_words,
    envelope_errors,
    input_schema,
    mcp_text,
)
from tests.contract.test_interface_contract import (
    Roots,
    answer,
    assert_alike,
    serve,
)
from tests.unit.test_hec import (
    DAILY,
    F_PART,
    HOURLY,
    RABA,
    hec_roots,
    read_dss,
    unzipped,
)

MCP = importlib.util.find_spec("mcp") is not None
TOOL = input_schema("series hec")["x-obserwator"]["operation_id"]
# Raba Górna's stage ends on 9 September, its flow on 11 September (stamps of RAS's
# Stage and Flow: the ends of the days 7 to 10).
DSS_OPTIONS: dict[str, Any] = {
    "dataset": DAILY,
    "station": RABA,
    "variables": ["H", "Q"],
    "program": "ras",
    "form": "dss",
    "start": "2024-09-07",
    "end": "2024-09-10",
}
DSS_NAME = f"obserwator_hec_{DAILY}_{RABA}_ras.dss"
SPAN = (datetime(2024, 9, 8), datetime(2024, 9, 11))
REFUSAL = {"option": "output", "reason": "output_required"}


@pytest.fixture(scope="module")
def roots(tmp_path_factory, fixture_roots) -> Roots:
    data, raw = hec_roots(
        tmp_path_factory.mktemp("hec-contract"),
        fixture_roots.raw.root,
        fixture_roots.data.root,
    )
    return Roots(data, raw)


def mcp_call(arguments: dict[str, Any], *, mode: str) -> Any:
    """The tool of ``series hec`` on a fresh MCP server (stdio ``write`` or ``http``)."""
    if mode == "http":
        from obserwator.mcp._calls import call_tool
        from obserwator.mcp._tools import catalog_tools

        tool = catalog_tools(mode="http")[TOOL]

        async def report(*_: object) -> None:
            return None

        return anyio.run(lambda: call_tool(tool, arguments, report=report))
    from mcp import Client

    from obserwator.mcp.server import create_server

    async def ask() -> Any:
        async with Client(create_server(mode="write", allow_dirs=ANYWHERE)) as client:
            return await client.call_tool(TOOL, arguments)

    return anyio.run(ask)


@pytest.mark.parametrize(
    "options",
    [
        {
            "dataset": DAILY,
            "station": RABA,
            "variables": ["H", "Q"],
            "program": "ras",
            "start": "2024-09-07",
            "end": "2024-09-10",
        },
        {
            "dataset": HOURLY,
            "station": RABA,
            "variables": ["Q"],
            "program": "hms",
            "tz": "UTC+01:00",
        },
    ],
    ids=["ras_daily", "hms_hourly"],
)
def test_a_table_is_one_envelope_in_python_cli_rest_and_mcp(
    options, roots, cli, rest, server, monkeypatch, tmp_path
):
    # The REST server answers for the hourly series only while its inputs, captures
    # private by default (ADR-031), are public in [obserwator.capture].
    config = tmp_path / "nogat.toml"
    config.write_text(
        "[obserwator.capture]\n"
        + "".join(f'"{key}" = "public"\n' for key in get_dataset(HOURLY).inputs or ()),
        encoding="utf-8",
    )
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    serve(server, monkeypatch, roots)
    python, printed, answered = (
        answer(interface, "series hec", options, roots.data, cli=cli, rest=rest)
        for interface in ("python", "cli", "rest")
    )

    assert python.result.table
    assert_alike("series hec", python, printed, answered, roots.data)
    if MCP:
        stdio = mcp_call({**options, "root": str(roots.data)}, mode="write")
        assert stdio.is_error is False, mcp_text(stdio)
        assert canonical(stdio.structured_content) == canonical(
            python.to_json(root=roots.data)
        )
        assert mcp_text(stdio) + "\n" == printed.stdout
        http = mcp_call(dict(options), mode="http")
        assert http.is_error is False, mcp_text(http)
        assert envelope_errors(http.structured_content) == []
        assert canonical(http.structured_content) == canonical(answered.json())


def contents(path: Path, scratch: Path) -> tuple[list[str], bytes, dict[str, Any]]:
    """A HEC ZIP without its write times: names, ATTRIBUTION.txt, the records read back."""
    names, members = unzipped(path)
    pathnames = [
        f"/RABA/{RABA} RABA GORNA/{parameter}//1Day/{F_PART}/"
        for parameter in ("STAGE", "FLOW")
    ]
    records = read_dss(members[DSS_NAME], pathnames, scratch, SPAN)
    return names, members["ATTRIBUTION.txt"], records


def test_a_dss_file_is_one_zip_in_python_cli_mcp_and_a_rest_attachment(
    roots, tmp_path, cli, rest, server, monkeypatch
):
    pytest.importorskip("hecdss")
    serve(server, monkeypatch, roots)
    given = {**DSS_OPTIONS, "root": roots.data}
    python = run_command("series hec", options={**given, "output": tmp_path / "p.zip"})
    printed = cli(*cli_words("series hec", {**given, "output": tmp_path / "c.zip"}))
    answered = rest.get(
        "/api/v1/series/hec",
        params={
            name: value if not isinstance(value, list) else ",".join(value)
            for name, value in DSS_OPTIONS.items()
        },
    )
    (tmp_path / "r.zip").write_bytes(answered.content)

    expected = contents(tmp_path / "p.zip", tmp_path)
    names, attribution, records = expected
    assert names == [DSS_NAME, "ATTRIBUTION.txt"]
    (stage,) = [n.message for n in python.notices if n.code == "stage_elevation"]
    said = ("", stage.localized("pl"), stage.localized("en"))
    assert attribution.decode() == "".join(
        f"{line}\n" for line in (*python.attribution, *python.terms_notice, *said)
    )
    assert [record["values"] for record in records.values()] == [
        [283.187, 283.197, None, None],
        [4.75, 5.0, 5.25, 5.5],
    ]
    assert printed.exit_code == 0, printed.output
    assert contents(tmp_path / "c.zip", tmp_path) == expected
    assert answered.status_code == 200, answered.text
    assert answered.headers["content-type"] == "application/zip"
    assert answered.headers["content-disposition"] == (
        f'attachment; filename="obserwator_hec_{DAILY}_{RABA}_ras.zip"'
    )
    assert answered.headers["x-obserwator-status"] == python.status == "ok"
    assert contents(tmp_path / "r.zip", tmp_path) == expected
    if MCP:
        stdio = mcp_call(
            {
                **DSS_OPTIONS,
                "root": str(roots.data),
                "output": str(tmp_path / "m.zip"),
                "check": False,
            },
            mode="write",
        )
        assert stdio.is_error is False, mcp_text(stdio)
        assert contents(tmp_path / "m.zip", tmp_path) == expected


def test_mcp_over_http_refuses_the_dss_form_as_stdio_refuses_it_without_output(
    roots, server, monkeypatch
):
    if not MCP:
        pytest.skip("the extra mcp is not installed")
    serve(server, monkeypatch, roots)

    refused = [
        mcp_call({**DSS_OPTIONS, "root": str(roots.data)}, mode="write"),
        mcp_call(dict(DSS_OPTIONS), mode="http"),
    ]

    for result in refused:
        assert result.is_error is True
        document = result.structured_content
        assert (document["code"], document["details"]) == (
            "validation_error",
            REFUSAL,
        )
