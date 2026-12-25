"""``obserwator config show``: the settings in force and where each comes from (DEV-18.6)."""

from typing import Any

import typer

from obserwator.cli._dispatch import (
    ObserwatorCommand,
    ObserwatorSubgroup,
    _json,
    _output,
    human,
)
from obserwator.config import environment_report
from obserwator.messages import localize

app = typer.Typer(help="cli.config_help", cls=ObserwatorSubgroup)


def _origin(entry: dict[str, Any]) -> str:
    if entry["source"] == "default":
        return human("cli.config_default")
    return f"{entry['source']} {entry['name']}"


def _render(report: dict[str, Any]) -> str:
    """Human-readable form of the report, in the language of the CLI."""
    file = report["config_file"]
    if file["error"] is not None:
        state = f"{human('cli.config_file_error')}: {file['error']}"
    else:
        state = human(
            "cli.config_file_exists" if file["exists"] else "cli.config_file_absent",
        )
    lines: list[str] = [
        human("cli.config_file_line", path=file["path"], state=state),
        human("cli.config_settings_title"),
    ]
    for key, entry in report["keys"].items():
        lines.append(f"  {key} = {_json(entry['value'])}  [{_origin(entry)}]")
    lines.append(human("cli.config_credentials_title"))
    for name, state in report["credentials"].items():
        shown = human(
            "cli.config_credential_present"
            if state == "present"
            else "cli.config_credential_missing",
        )
        lines.append(f"  {name}: {shown}")
    for name, entry in report["credential_sources"].items():
        if entry["source"] is not None:
            shown = human("cli.config_credential_from", source=entry["source"])
            lines.append(f"  {name}: {shown}")
    # The data root and the raw root (ADR-017 D5), each with its source and size.
    for key, unset, line in (
        ("store", "cli.config_store_unset", "cli.config_store"),
        ("raw_store", "cli.config_raw_store_unset", "cli.config_raw_store"),
    ):
        store = report[key]
        if store["root"] is None:
            lines.append(human(unset))
            continue
        size = store["size_bytes"]
        lines.append(
            human(
                line,
                root=store["root"],
                origin=_origin(store),
                size=(
                    human("cli.config_store_no_directory")
                    if size is None
                    else f"{size} B"
                ),
            )
        )
    # The instance's section (ADR-025) and what keeps a server from starting or warns.
    instance = report.get("instance")
    if instance is None:
        lines.append(human("cli.config_instance_none"))
    else:
        lines.append(human("cli.config_instance_title"))
        for key, value in instance.items():
            lines.append(f"  {key} = {_json(value)}")
    # The captures (ADR-030 D5, D7): the spool and each source's publication state.
    capture = report.get("capture")
    if capture is not None:
        lines.append(human("cli.config_capture_title", spool=capture["spool"]))
        for key, entry in capture["sources"].items():
            lines.append(f"  {key} = {entry['state']}  [{_origin(entry)}]")
    # The provider files (ADR-033): each file and the provider it adds.
    files = report.get("provider_files") or []
    if files:
        lines.append(human("cli.config_provider_files_title"))
        for entry in files:
            provider = entry["provider"] or human("cli.config_provider_file_unused")
            lines.append(f"  {entry['path']} = {provider}")
    problems = report.get("problems") or []
    if not problems:
        lines.append(human("cli.config_no_problems"))
    else:
        lines.append(human("cli.config_problems_title"))
        for problem in problems:
            text = localize(problem["message"], _output().lang)
            lines.append(f"  [{problem['code']}] {problem['option']}: {text}")
    return "\n".join(lines)


@app.command(
    "show",
    cls=ObserwatorCommand,
    help="cli.config_show_help",
    epilog="obserwator config show\nobserwator config show --json",
)
def show(
    as_json: bool = typer.Option(
        False,
        "--json",
        help="cli.help_json",
    ),
) -> None:
    """Show the settings in force (``obserwator-config/1`` with ``--json``)."""
    report = environment_report()
    typer.echo(_json(report) if as_json else _render(report))
