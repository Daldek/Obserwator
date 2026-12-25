"""Generate ``interface/``, the snapshot of Obserwator's public interfaces (AGI-4.5).

Nogat's conformance checker reads the committed snapshot at a candidate's commits
(AGI-4.7). This script reads every member from Obserwator itself, in this process,
with Nogat's reference module ``scripts/nogat_interface.py`` (a byte-for-byte copy,
DEV-15.6):

* ``catalog.json``: every command of ``obserwator commands schema --command``,
  unchanged;
* ``cli.json``: the Typer tree of ``obserwator``;
* ``mcp.json``: the tools an in-memory MCP client lists of the server in its
  read-only mode;
* ``openapi.json`` and ``routes.json``: the OpenAPI document of the REST API and the
  routes of its app (``api``) and of the GUI (``gui``);
* ``library.json``: the signatures of ``obserwator.__all__`` and of the ``__all__`` of
  each module named public (``PUBLIC_MODULES``, AGI-7.1);
* ``config.json``: ``obserwator config show --json`` at its defaults, the default
  directories written ``<data_dir>``, ``<cache_dir>``, ``<state_dir>``, credentials
  without values, those of ``credential_sources`` with their ``files``;
* ``errors.json``: the codes Obserwator reports, with their exit and HTTP codes;
* ``calls.json``: the command line of each analysis definition's program and each of
  its variants (``obserwator.store.analysis_registry``), the files and the values
  taken from other results written ``<file>`` and ``<picked>``.

While the members are read no ``OBSERWATOR_*`` or ``NOGAT_*`` variable is set,
``NOGAT_CONFIG`` names an empty file and ``XDG_CONFIG_HOME`` its directory, without key
files, so the snapshot is the same on every machine;
the environment is restored afterwards.

Usage::

    uv run scripts/generate_interface.py            # write interface/
    uv run scripts/generate_interface.py --check    # fail when interface/ is stale
"""

import argparse
import contextlib
import filecmp
import importlib
import importlib.util
import json
import os
import shlex
import sys
import tempfile
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DIRECTORY = ROOT / "interface"
COMMAND = "uv run scripts/generate_interface.py"
PREFIXES = ("OBSERWATOR_", "NOGAT_")
# The modules public beside the top-level package (AGI-7.1); docs/USAGE.md says what
# each is for.
PUBLIC_MODULES = ("obserwator.testing",)


def _reference() -> ModuleType:
    """Import the copy of Nogat's ``nogat_interface.py`` beside this script."""
    spec = importlib.util.spec_from_file_location(
        "nogat_interface", Path(__file__).with_name("nogat_interface.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def _isolated() -> Iterator[None]:
    """Hide the settings of the environment and the configuration file."""
    saved = dict(os.environ)
    with tempfile.TemporaryDirectory(prefix="obserwator-interface-") as empty:
        for name in [n for n in os.environ if n.startswith(PREFIXES)]:
            del os.environ[name]
        path = Path(empty) / "nogat.toml"
        path.write_text("", encoding="utf-8")
        os.environ["NOGAT_CONFIG"] = str(path)
        os.environ["XDG_CONFIG_HOME"] = empty  # and no key file of the machine
        try:
            yield
        finally:
            os.environ.clear()
            os.environ.update(saved)


def _run(argv: list[str]) -> str:
    """Run ``obserwator <argv[1:]>`` in this process; return its stdout."""
    from typer.testing import CliRunner

    from obserwator.cli.main import app

    result = CliRunner().invoke(app, argv[1:], catch_exceptions=False)
    if result.exit_code != 0:
        raise RuntimeError(
            f"{' '.join(argv)} ended with {result.exit_code}: {result.output}"
        )
    return str(result.stdout)


def _mcp(reference: ModuleType) -> dict[str, Any]:
    """Read the tools an in-memory MCP client lists."""
    import anyio
    from mcp import Client

    from obserwator.mcp.server import create_server

    async def listing() -> list[Any]:
        async with Client(create_server(mode="read")) as client:
            return list((await client.list_tools()).tools)

    snapshot: dict[str, Any] = reference.read_mcp(anyio.run(listing), "obserwator")
    return snapshot


def _routes(reference: ModuleType) -> dict[str, Any]:
    """Read the routes of the REST API and of the GUI."""
    from obserwator.api.main import app
    from obserwator.gui import create_app

    # An empty root of its own: the default one overlaps the GUI's files and warns.
    root = Path(os.environ["NOGAT_CONFIG"]).parent / "root"
    snapshot: dict[str, Any] = reference.read_routes(
        {"api": app, "gui": create_app(root=root)}, "obserwator"
    )
    return snapshot


def _config(reference: ModuleType) -> dict[str, Any]:
    """Read ``config show --json`` at its defaults, the directories as placeholders."""
    shown = json.loads(_run(["obserwator", "config", "show", "--json"]))
    keys = (shown.get("result") or shown)["keys"]
    # obserwator-config/1 released `credentials` as texts; the entries with their
    # `files` (DEV-18.6) stand beside them until its next number.
    shown["credentials"] |= shown["credential_sources"]
    snapshot: dict[str, Any] = reference.read_config(
        shown,
        "obserwator",
        placeholders={
            f"<{name}>": keys[name]["value"]
            for name in ("data_dir", "cache_dir", "state_dir")
        },
    )
    return snapshot


def _old_commands() -> dict[str, str]:
    """Return each old command name with the one to use instead (AGI-3.20)."""
    from obserwator.commands import _OLD_COMMANDS

    renamed = {old: new for old, (_, new) in _OLD_COMMANDS.items()}
    return {**renamed, "version": "--version"}


def _next_major() -> str:
    """The release that removes the old names (AGI-3.20)."""
    from obserwator.commands import _NEXT_MAJOR

    return _NEXT_MAJOR


def _errors() -> dict[str, Any]:
    """Return the codes Obserwator reports, with their exit and HTTP codes."""
    from obserwator.exceptions import ERROR_CODES

    return {
        "schema": "obserwator-errors/1",
        "errors": [
            {
                "code": code,
                "exit_code": ERROR_CODES[code].exit_code,
                "http_status": ERROR_CODES[code].http_status,
            }
            for code in sorted(ERROR_CODES)
        ],
    }


def _value(value: object) -> str:
    """Write an option's value as the command line takes it."""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return ",".join(_value(item) for item in value)
    return json.dumps(value)


def stored_calls() -> Mapping[str, Any]:
    """Return the command line of each analysis definition and variant, as sent."""
    from obserwator._programs import _RENAMED, TOOLS, _today
    from obserwator.store.analysis_registry import analysis_definitions

    commands = []
    for definition in analysis_definitions():
        picked = list(dict.fromkeys(pick.option for pick in definition.picks))
        for variant in definition.variants:
            options: dict[str, object] = {**definition.options, **variant.options}
            options.update({item.option: "<file>" for item in variant.inputs})
            options.update(dict.fromkeys(picked, "<picked>"))
            # A program of today knows every present name
            known = _RENAMED.get(definition.command, {}).keys()
            options = _today(definition.command, options, known)
            words = [definition.program, *definition.command.split()]
            for name, value in options.items():
                words += ["--" + name.replace("_", "-"), _value(value)]
            producer = TOOLS[definition.program].name
            commands.append({"producer": producer, "line": shlex.join(words)})
    return {"commands": commands, "rest": []}


def snapshot() -> tuple[dict[str, Any], dict[str, str]]:
    """Read the nine members of ``interface/``."""
    reference = _reference()
    readers: dict[str, Callable[[], Any]] = {
        "catalog.json": lambda: reference.read_catalog(
            ["obserwator"], requires_command=True, run=_run
        ),
        "cli.json": lambda: reference.read_typer(
            __import__("obserwator.cli.main", fromlist=["app"]).app,
            "obserwator",
            program="obserwator",
            old_commands=_old_commands(),
            removed_in=_next_major(),
        ),
        "mcp.json": lambda: _mcp(reference),
        "openapi.json": lambda: reference.read_openapi(
            __import__("obserwator.api.main", fromlist=["app"]).app
        ),
        "routes.json": lambda: _routes(reference),
        "library.json": lambda: reference.read_library(
            __import__("obserwator"),
            "obserwator",
            modules=[importlib.import_module(name) for name in PUBLIC_MODULES],
        ),
        "config.json": lambda: _config(reference),
        "errors.json": _errors,
        "calls.json": lambda: reference.read_calls(stored_calls, "obserwator"),
    }
    with _isolated():
        members = {name: read() for name, read in readers.items()}
    return members, {}


def write(directory: Path) -> None:
    """Write ``interface/`` into ``directory``."""
    members, absent = snapshot()
    _reference().write_interface(directory, members, absent=absent)


def stale(directory: Path = DIRECTORY) -> list[str]:
    """Return the files of ``directory`` that differ from a fresh snapshot."""
    with tempfile.TemporaryDirectory(prefix="obserwator-interface-") as fresh:
        write(Path(fresh))
        expected = {p.name for p in Path(fresh).iterdir()}
        found = {p.name for p in directory.iterdir()} if directory.is_dir() else set()
        return sorted(
            name
            for name in expected | found
            if name not in expected
            or name not in found
            or not filecmp.cmp(Path(fresh) / name, directory / name, shallow=False)
        )


def main() -> int:
    """Write or check ``interface/``; 1 when ``--check`` finds a stale file."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="fail when stale")
    args = parser.parse_args()
    if not args.check:
        write(DIRECTORY)
        return 0
    differing = stale()
    if differing:
        print(
            f"interface/ is stale: {', '.join(differing)}; run `{COMMAND}`",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
