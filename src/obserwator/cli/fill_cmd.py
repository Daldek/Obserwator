"""
``obserwator store fill``: everything the settings allow in one call (ADR-080).

Outside the catalog, as ``store prune`` is: a job of hours or days is started by the one
who runs the computer, never by a request to a server.
"""

from __future__ import annotations

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from threading import Event
from types import FrameType

import typer

from obserwator.cli._dispatch import (
    _EXIT_CODES,
    ObserwatorCommand,
    _error_line,
    _failure,
    _interrupt,
    _json,
    _output,
    _to_stdout,
)
from obserwator.config import store_root
from obserwator.instance import load_instance
from obserwator.messages import Lang, Message, localize, message
from obserwator.store.fill import FillReport, FillStep, plan_fill, run_fill, run_process
from obserwator.store.types import CommandResult

COMMAND = "store fill"


def _lines(report: FillReport, lang: Lang, *, check: bool) -> str:
    """The plan or the outcome for a person."""
    found: list[str | Message] = []
    if check:
        found.append(
            message(
                "fill.plan_heading",
                count=len(report.steps),
                raw_root=report.raw_root,
                root=report.root,
            )
        )
        found += [f"  {step.brief}" for step in report.steps]
        found.append(message("fill.estimates_heading"))
        for item in report.estimates:
            size, hours = item.download_mb, item.hours
            found.append(
                message(
                    "fill.estimate",
                    provider=item.provider,
                    size=message("fill.size_unknown")
                    if size is None
                    else message("fill.size", size=f"{size / 1000:.1f}"),
                    time=message("fill.hours_unknown")
                    if hours is None
                    else message("fill.hours", hours=hours),
                )
            )
    else:
        ok, part, failed = (
            sum(step.status == status for step in report.steps)
            for status in ("ok", "partial", "failed")
        )
        found += [
            f"  {step.status}: {step.brief}"
            for step in report.steps
            if step.status in ("partial", "failed")
        ]
        found.append(
            message(
                "fill.done",
                ok=ok,
                partial=part,
                failed=failed,
                rest=len(report.steps) - ok - part - failed,
            )
        )
        if report.status == "cancelled":
            found.append(message("fill.again"))
        elif report.status != "ok":
            found.append(message("fill.again_whole"))
    if report.left_out:
        found.append(message("fill.left_heading"))
        found += ["  " + localize(item.text, lang) for item in report.left_out]
    return "\n".join(localize(line, lang) for line in found)


@contextmanager
def _stopping() -> Iterator[Event]:
    """Ctrl+C, and SIGTERM of a service that stops, ask the run to end."""

    def handle(signum: int, frame: FrameType | None) -> None:
        requested.set()

    with _interrupt() as requested:
        previous = signal.signal(signal.SIGTERM, handle)
        try:
            yield requested
        finally:
            signal.signal(signal.SIGTERM, previous)


def fill(
    raw_root: Path | None = typer.Option(
        None, "--raw-root", metavar="cli.metavar_path", help="fill.help_raw_root"
    ),
    root: Path | None = typer.Option(
        None, "--root", metavar="cli.metavar_path", help="fill.help_root"
    ),
    first_year: int | None = typer.Option(
        None, "--first-year", metavar="YYYY", help="fill.help_first_year"
    ),
    check: bool = typer.Option(False, "--check", help="fill.help_check"),
    as_json: bool = typer.Option(False, "--json", help="cli.help_json"),
) -> None:
    """Fetch and build everything the settings allow."""
    now = datetime.now(UTC)
    if first_year is not None and not 1800 <= first_year <= now.year:
        text = message("fill.bad_first_year", last=now.year)
        details = {"option": "first_year", "value": first_year}
        raise typer.Exit(
            _error_line("validation_error", text, details, command=COMMAND)
        )
    lang = _output().lang

    def on_step(number: int, count: int, step: FillStep) -> None:
        text = message("fill.step", number=number, count=count, call=step.brief)
        typer.echo(localize(text, lang), err=True)

    try:
        report = plan_fill(
            (raw_root or store_root(kind="raw").root).absolute(),
            (root or store_root(kind="data").root).absolute(),
            instance=load_instance(),
            first_year=first_year,
            now=now,
        )
        if not check:
            with _stopping() as requested:
                report = run_fill(
                    report,
                    first_year=first_year,
                    run=partial(run_process, lang=lang),
                    on_step=on_step,
                    cancel=requested.is_set,
                )
        result = CommandResult(COMMAND, check, report.status, report, ())
        if as_json:
            shown = _json(result.to_json(root=report.root, lang=lang))
        else:
            shown = _lines(report, lang, check=check)
        _to_stdout(typer.echo, shown)
    except (KeyboardInterrupt, Exception) as exc:
        raise typer.Exit(_failure(exc, COMMAND)) from None
    raise typer.Exit(_EXIT_CODES[result.status])


def register(group: typer.Typer) -> None:
    """Add the command to the group ``store`` of the catalog's commands."""
    group.command(
        "fill",
        cls=ObserwatorCommand,
        help="fill.help",
        epilog=(
            "obserwator store fill --check\nobserwator store fill --first-year 1995"
        ),
    )(fill)
