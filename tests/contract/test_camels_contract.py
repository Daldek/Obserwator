"""CAMELS-PL's ``--release`` alike in Python, the CLI, REST and MCP (ADR-036).

``datasets files`` of a release is offline. REST serves the release only where the
instance turns E-OBS on (``e_obs = "on"``; `tests/unit/test_api_camels.py` refuses it
without), so its server here has that instance.
"""

import json

import anyio
import pytest
from mcp import Client

from obserwator.api.instance import served_instance
from obserwator.commands import run_command
from obserwator.exceptions import ObserwatorValidationError
from obserwator.mcp.server import create_server
from tests.contract.support import (
    ANYWHERE,
    canonical,
    cli_words,
    input_schema,
    mcp_text,
    rest_request,
)

COMMAND = "datasets files"
RELEASE = "pl.camels.release"


@pytest.fixture
def e_obs(monkeypatch, tmp_path):
    """A deployment whose instance serves the datasets under the E-OBS data policy."""
    config = tmp_path / "nogat.toml"
    config.write_text('[obserwator.instance]\ne_obs = "on"\n', encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    served_instance.cache_clear()
    yield
    served_instance.cache_clear()


def mcp(options):
    """The tool of ``datasets files`` on a stdio server that only reads."""
    name = input_schema(COMMAND)["x-obserwator"]["operation_id"]

    async def answer():
        async with Client(create_server(mode="read", allow_dirs=ANYWHERE)) as client:
            return await client.call_tool(name, options)

    return anyio.run(answer)


@pytest.mark.parametrize(
    ("release", "file"),
    [("2.0.0", "CAMELS_PL_2.0.zip"), ("2.2.0", "CAMELS_PL_2.2.0.zip")],
)
def test_the_file_of_a_release_is_alike_in_every_interface(
    release, file, e_obs, cli, rest
):
    options = {"dataset": RELEASE, "release": release}

    python = run_command(COMMAND, options=options).to_json()
    printed = cli(*cli_words(COMMAND, options))
    served = rest.request(**rest_request(COMMAND, options))
    called = mcp(options)

    (item,) = python["result"]
    assert item["server_path"].endswith(f"/files/{file}")
    assert printed.exit_code == 0, printed.output
    assert canonical(json.loads(printed.stdout)) == canonical(python)
    assert served.status_code == 200
    assert canonical(served.json()) == canonical(python)
    assert called.is_error is False, mcp_text(called)
    assert canonical(called.structured_content) == canonical(python)


@pytest.mark.parametrize(
    ("release", "reason"), [("1.0.0", "refused"), ("9.9.9", "unknown_release")]
)
def test_a_refused_or_unknown_release_is_the_same_error_in_every_interface(
    release, reason, e_obs, cli, rest
):
    options = {"dataset": RELEASE, "release": release}
    expected = {"option": "release", "value": release, "reason": reason}

    with pytest.raises(ObserwatorValidationError) as raised:
        run_command(COMMAND, options=options)
    printed = cli(*cli_words(COMMAND, options))
    served = rest.request(**rest_request(COMMAND, options))
    called = mcp(options)

    assert raised.value.details == expected
    assert printed.exit_code == 2
    document = json.loads(printed.stderr.splitlines()[-1])
    assert (document["code"], document["details"]) == ("validation_error", expected)
    assert served.status_code == 400
    assert served.json()["details"] == expected
    assert called.is_error is True
    assert json.loads(mcp_text(called))["details"] == expected


def test_release_is_refused_for_a_dataset_not_published_in_releases(e_obs, cli, rest):
    options = {"dataset": "pl.imgw.hydro_daily", "years": "2024", "release": "2.1.0"}

    with pytest.raises(ObserwatorValidationError) as raised:
        run_command(COMMAND, options=options)
    printed = cli(*cli_words(COMMAND, options))
    served = rest.request(**rest_request(COMMAND, options))

    assert raised.value.details["reason"] == "not_released"
    assert printed.exit_code == 2
    assert json.loads(printed.stderr.splitlines()[-1])["details"] == (
        raised.value.details
    )
    assert served.json()["details"] == raised.value.details
