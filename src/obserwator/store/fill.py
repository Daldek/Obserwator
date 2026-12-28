"""
The one call that fetches and builds everything the settings allow (``store fill``, ADR-080).

`plan_fill` derives the steps from the registry and the settings: for each provider the
instance serves the station lists, the files its series are built from, the series and
the catalog, and at the end the analyses. Every step is a call of another command, so a
step does nothing that command does not, and may be run by hand. `run_fill` runs them one
after another, each in a process of its own: what a long build held is given back, and a
step that fails does not stop the next.

Resuming is that of the commands: a file that is stored is not fetched again, a series
whose inputs did not change is not built again. Beside that a run writes down each step it
finished (``<state_dir>/obserwator/fill``), and a run that was cut short goes on from
there; one that reached its end leaves nothing to go on from.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import ClassVar, Final, Literal

from obserwator import _environment as environment
from obserwator._jsonable import iso_utc
from obserwator.captures import publication, switched_off
from obserwator.config import Settings
from obserwator.datasets import (
    DatasetDescriptor,
    builds_profiles,
    builds_series,
    datasets,
    get_dataset,
    get_provider,
    monthly_series,
)
from obserwator.exceptions import ObserwatorError, ObserwatorValidationError
from obserwator.instance import Instance
from obserwator.messages import Lang, message
from obserwator.store.reader import read_station_list
from obserwator.store.sync import _selection

__all__ = ["FILL_SCHEMA", "FillReport", "FillStep", "LeftOut", "plan_fill", "run_fill"]

FILL_SCHEMA = "obserwator-fill/1"
StepStatus = Literal["planned", "done", "ok", "partial", "failed", "cancelled"]

_FOLLOWS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "pl.imgw.hydro_details": "pl.imgw.hydro_states_current",
        "pl.imgw.meteo_details": "pl.imgw.meteo_states_current",
    }
)
"""The station pages of hydro.imgw.pl, no source of ``[obserwator.capture]`` themselves,
and the source of the same service whose state decides whether they are fetched."""
_PACE: Final[Mapping[str, int]] = MappingProxyType(
    {
        "pl.imgw.hydro_operational": 150,
        "cz.chmu.hydro_recent": 75,
        "pl.pig.groundwater_operational": 10,
        "pl.pig.groundwater_logger": 5,
    }
)
"""The minutes a harvest spreads its requests over (``--pace-min``)."""


@dataclass(frozen=True)
class Estimate:
    """
    The whole record of a provider, first download and build: size and time, roughly.

    Measured or added up from the providers' lists in 2026 (``docs/providers``), at one
    file at a time and one core; None where nobody measured it.
    """

    provider: str
    download_mb: int | None
    hours: int | None


ESTIMATES: Final[Mapping[str, Estimate]] = MappingProxyType(
    {
        item.provider: item
        for item in (
            # The archives 1.1 GB, the telemetry 17 MB a month from 2008.
            Estimate("IMGW", 5_000, 24),
            # Daily hydrology 0.6 GB, meteorology about 7 GB, hourly hydrology 5.9 GB.
            Estimate("CHMU", 13_500, 48),
            # The harvests of the last 30 days, a request every 5 s (ADR-082).
            Estimate("PIG", None, 4),
            Estimate("CAMELS", 1_550, 1),
            Estimate("CAMELSCHMU", 707, 1),
            Estimate("CMEMS", 2_500, None),
            # 10,900 files, a request every 5 s.
            Estimate("SMHI", 1_780, 16),
            # Over 90,000 requests, one every 2 s.
            Estimate("SYKE", None, 50),
            Estimate("FMI", 200, None),
        )
    }
)


@dataclass(frozen=True)
class FillStep:
    """
    One call of a run.

    Attributes
    ----------
    key : str
        What tells the step from the others: its command and its dataset or provider.
    provider : str or None
        The provider; None for the analyses of all.
    command : str
        The command, as ``store sync``.
    options : tuple of str
        Its options, as on the command line.
    stations_of : str or None
        The provider whose stored list of meteorological stations gives ``--stations``
        when the step begins (ČHMÚ's daily meteorology names its stations).
    status : str
        ``planned``; ``done`` by the run that was cut short; ``ok``, ``partial`` (some of
        it did not come, the next run asks again), ``failed`` or ``cancelled``.
    seconds : float or None
        How long it took.
    """

    PROPERTIES: ClassVar[tuple[str, ...]] = ("call",)

    key: str
    provider: str | None
    command: str
    options: tuple[str, ...]
    stations_of: str | None = None
    status: StepStatus = "planned"
    seconds: float | None = None

    @property
    def call(self) -> str:
        """The command line of the step."""
        return shlex.join(["obserwator", *self.command.split(), *self.options])

    @property
    def brief(self) -> str:
        """The command line without the roots, which are those of every step."""
        kept: list[str] = []
        options = iter(self.options)
        for option in options:
            if option in ("--root", "--raw-root"):
                next(options)
            else:
                kept.append(option)
        return shlex.join([*self.command.split(), *kept])


@dataclass(frozen=True)
class LeftOut:
    """A provider or a dataset the settings leave out, and why (``reason``, ``text``)."""

    what: str
    reason: Literal["provider_off", "private", "off", "restricted"]
    text: str


@dataclass(frozen=True)
class FillReport:
    """
    The plan or the outcome of ``store fill`` (``obserwator-fill/1``).

    Attributes
    ----------
    raw_root, root : Path
        The raw root and the data root.
    steps : tuple of FillStep
        The steps in their order.
    left_out : tuple of LeftOut
        What the settings leave out.
    providers : tuple of str
        The providers whose data are fetched.
    resumed : bool
        Whether the run goes on from one that was cut short.
    """

    SCHEMA: ClassVar[str] = FILL_SCHEMA
    PROPERTIES: ClassVar[tuple[str, ...]] = ("estimates",)

    raw_root: Path
    root: Path
    steps: tuple[FillStep, ...]
    left_out: tuple[LeftOut, ...]
    providers: tuple[str, ...]
    resumed: bool = False

    @property
    def status(self) -> Literal["ok", "partial", "failed", "cancelled"]:
        """``cancelled`` when cut short, else by how many of the steps went well."""
        found = {step.status for step in self.steps}
        if "cancelled" in found:
            return "cancelled"
        if found <= {"ok", "done", "planned"}:
            return "ok"
        return "failed" if found == {"failed"} else "partial"

    @property
    def estimates(self) -> tuple[Estimate, ...]:
        """The estimate of each provider; one without numbers where none was measured."""
        return tuple(
            ESTIMATES.get(key, Estimate(key, None, None)) for key in self.providers
        )


# --- the plan -------------------------------------------------------------------------


def _withheld(key: str) -> LeftOut | None:
    """Why a dataset is not fetched by the settings; None for one that is."""
    source = _FOLLOWS.get(key, key)
    descriptor = get_dataset(source)
    if descriptor.tier == "verified":
        return None
    if switched_off(source):
        return LeftOut(key, "off", message("fill.off", dataset=key, source=source))
    if publication(source) == "private":
        text = (
            message("fill.private", dataset=key)
            if source == key
            else message("fill.private_pages", dataset=key, source=source)
        )
        return LeftOut(key, "private", text)
    return None


def _years(
    descriptor: DatasetDescriptor, first_year: int | None, now: datetime
) -> tuple[str, ...]:
    """
    ``--years`` of a file dataset, where it needs it or was asked for and takes it.

    What `store sync` takes is asked of its own check of the options, which makes no
    request. Each dataset begins with the first year it is published for, so one that
    begins later is no reason to refuse the call.
    """

    def takes(years: str | None) -> bool:
        try:
            _selection([descriptor.key], years, None, None)
        except ObserwatorValidationError:
            return False
        return True

    first = max(first_year or 0, descriptor.first_year or 0)
    if first:
        years = f"{min(first, now.year)}-{now.year}"
        if (first_year is not None or not takes(None)) and takes(years):
            return ("--years", years)
    return ()


def plan_fill(
    raw_root: Path,
    root: Path,
    /,
    *,
    instance: Instance | None,
    first_year: int | None = None,
    now: datetime | None = None,
) -> FillReport:
    """
    The steps of a run by the settings in force, offline.

    Parameters
    ----------
    raw_root, root : Path
        The raw root and the data root.
    instance : Instance or None
        The instance the servers apply; None serves every provider.
    first_year : int or None, optional
        The first year of the measurements; without it every dataset from its first.
    now : datetime or None, optional
        The time of the plan.

    Returns
    -------
    FillReport
        Every step ``planned``.
    """
    now = now or datetime.now(UTC)
    raw, data = ("--raw-root", str(raw_root)), ("--root", str(root))
    served = tuple(
        dict.fromkeys(d.provider for d in datasets())
        if instance is None
        else instance.served
    )
    left_out = [
        LeftOut(
            name,
            "provider_off",
            message("fill.provider_off", provider=get_provider(name).short_name),
        )
        for name in dict.fromkeys(d.provider for d in datasets())
        if name not in served
    ]
    steps: list[FillStep] = []
    synced: set[str] = set()

    def sync(provider: str, keys: Sequence[str]) -> bool:
        """Add the steps that fetch datasets; whether one of them is fetched."""
        fetched = False
        for key in dict.fromkeys(keys):
            if key in synced:
                fetched = True
                continue
            why = _withheld(key)
            if why is not None:
                if why not in left_out:
                    left_out.append(why)
                continue
            descriptor = get_dataset(key)
            options = ["--root", str(raw_root), "--datasets", key]
            stations_of = None
            if key in _PACE:
                options += ["--pace-min", str(_PACE[key])]
            else:
                options += _years(descriptor, first_year, now)
                if _needs_stations(key):
                    stations_of = provider
            options += ["--dns-wait-min", "10"]
            steps.append(
                FillStep(
                    f"store sync {key}",
                    provider,
                    "store sync",
                    tuple(options),
                    stations_of,
                )
            )
            synced.add(key)
            fetched = True
        return fetched

    for name in served:
        adapter = get_provider(name).adapter
        sources = (*adapter.station_sources, *adapter.optional_sources)
        sync(name, [key for key in sources if key not in _PACE])
        catalog = ("--provider", name, *raw, *data)
        steps.append(
            FillStep(f"stations build {name}", name, "stations build", catalog)
        )
        for descriptor in datasets():
            if descriptor.provider != name or not (
                builds_series(descriptor) or builds_profiles(descriptor)
            ):
                continue
            if descriptor.key in adapter.restricted and not (
                instance is not None and instance.e_obs
            ):
                text = message("fill.restricted", dataset=descriptor.key)
                left_out.append(LeftOut(descriptor.key, "restricted", text))
                continue
            inputs = (
                descriptor.inputs if descriptor.inputs is not None else [descriptor.key]
            )
            if not sync(name, inputs):
                continue
            options = ["--dataset", descriptor.key, *raw, *data]
            if first_year is not None and (
                monthly_series(descriptor) or builds_profiles(descriptor)
            ):
                options += ["--start", f"{first_year}-01-01"]
            steps.append(
                FillStep(
                    f"series build {descriptor.key}",
                    name,
                    "series build",
                    tuple(options),
                )
            )
        # Another provider's file that places its stations, where that one is served.
        borrowed = [
            key for key in adapter.located_by if get_dataset(key).provider in served
        ]
        sync(name, borrowed)
        # Again with the series: they tell the kind of a station no list has any more.
        again = f"stations build {name} (with its series)"
        steps.append(FillStep(again, name, "stations build", catalog))
    workers = str(max(1, (os.cpu_count() or 1) // 2))
    options_ = (*data, "--workers", workers)
    steps.append(FillStep("analyses build", None, "analyses build", options_))
    return FillReport(raw_root, root, tuple(steps), tuple(left_out), served)


def _needs_stations(key: str) -> bool:
    """Whether ``store sync`` of a dataset has to be told its stations (offline)."""
    try:
        _selection([key], None, None, None)
    except ObserwatorValidationError as exc:
        return exc.details.get("option") == "stations"
    return False


# --- the run --------------------------------------------------------------------------


@dataclass
class _Journal:
    """The steps a run finished, on the disk until the run reaches its end."""

    path: Path
    first_year: int | None
    done: list[str] = field(default_factory=list)

    @classmethod
    def of(cls, raw_root: Path, first_year: int | None) -> _Journal:
        """The journal of the raw root, with the steps of a run that was cut short."""
        directory = Settings().state_dir.expanduser() / environment.TOOL / "fill"
        name = hashlib.sha256(os.fsencode(raw_root.absolute())).hexdigest()[:16]
        found = cls(directory / f"{name}.json", first_year)
        try:
            kept = json.loads(found.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return found
        if isinstance(kept, dict) and kept.get("first_year") == first_year:
            done = kept.get("done")
            found.done = [str(key) for key in done] if isinstance(done, list) else []
        return found

    def add(self, key: str) -> None:
        """Write down a finished step, by a rename: a cut leaves the list whole."""
        self.done.append(key)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        document = {
            "first_year": self.first_year,
            "done": self.done,
            "written_at": iso_utc(datetime.now(UTC)),
        }
        staged = self.path.with_suffix(".new")
        staged.write_text(json.dumps(document), encoding="utf-8")
        staged.replace(self.path)

    def close(self) -> None:
        """The run reached its end: the next one begins anew."""
        self.path.unlink(missing_ok=True)


def run_process(
    arguments: Sequence[str], cancelled: Callable[[], bool], *, lang: Lang = "en"
) -> int:
    """Run ``obserwator`` in a process of its own; its text goes to standard error."""
    call = [sys.executable, "-m", "obserwator.cli.main", *arguments, "--lang", lang]
    with subprocess.Popen(call, stdout=sys.stderr) as process:
        while True:
            try:
                return process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                if cancelled():
                    process.terminate()


def _stations(raw_root: Path, provider: str) -> str:
    """The stations of a provider's stored list of meteorological ones, for an option."""
    listed = read_station_list(raw_root, kind="meteo", provider=provider)
    return ",".join(sorted({station.station_code for station in listed}))


def run_fill(
    plan: FillReport,
    /,
    *,
    first_year: int | None = None,
    run: Callable[[Sequence[str], Callable[[], bool]], int] = run_process,
    on_step: Callable[[int, int, FillStep], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> FillReport:
    """
    Run the steps of a plan one after another.

    A step that fails leaves the next ones to run; one whose exit code says that a part
    did not come (10) is ``partial``. A run that is cancelled, or whose process ends, is
    gone on with by the next one: the steps it finished are ``done``.

    Parameters
    ----------
    plan : FillReport
        The plan (`plan_fill`).
    first_year : int or None, optional
        That of the plan: a run of another first year does not go on from it.
    run : callable, optional
        Runs a command line of ``obserwator`` and gives its exit code.
    on_step : callable, optional
        Called before each step with its number, how many there are and the step.
    cancel : callable, optional
        Polled before each step and while one runs.

    Returns
    -------
    FillReport
        The steps with their statuses and times.
    """
    cancelled = cancel or (lambda: False)
    journal = _Journal.of(plan.raw_root, first_year)
    before = frozenset(journal.done)
    steps: list[FillStep] = []
    stopped = False
    for number, step in enumerate(plan.steps, start=1):
        stopped = stopped or cancelled()
        if stopped:
            steps.append(replace(step, status="cancelled"))
            continue
        if step.key in before:
            steps.append(replace(step, status="done"))
            continue
        if on_step is not None:
            on_step(number, len(plan.steps), step)
        began = time.monotonic()
        status: StepStatus
        try:
            arguments = [*step.command.split(), *step.options]
            if step.stations_of is not None:
                arguments += ["--stations", _stations(plan.raw_root, step.stations_of)]
            code = run(arguments, cancelled)
        except ObserwatorError:
            # Its list of stations did not come: the step that fetches it says why.
            code = 1
        if cancelled() or code == 130:
            status, stopped = "cancelled", True
        else:
            status = "ok" if code == 0 else "partial" if code == 10 else "failed"
            if status != "failed":
                journal.add(step.key)
        steps.append(replace(step, status=status, seconds=time.monotonic() - began))
    if not stopped:
        journal.close()
    return replace(plan, steps=tuple(steps), resumed=bool(before))
