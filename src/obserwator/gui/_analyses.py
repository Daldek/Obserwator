"""
The analyses of a station: the stored results, and a person's choices on request.

``obserwator analyses build`` stores the result of every analysis of every station
over its whole record in the data root (ADR-016); the GUI lists and shows them
(`list_analyses`, `read_analysis`). With a person's choices (a period, a distribution, a
threshold) it has the analysis computed on the fly (`compute_analysis`,
ADR-013 D7): at most two computations at a time, 30 s each, the result held in this server's
memory only (500 results, per series versions, id, options and versions of the programs) and
never written to the data root or to disk; requests for a result being computed wait for
that computation. At most ``analyses_queue`` computations wait for a place, half of them
of one client; past that the answer is ``rate_limited``. The programs of Hydrolog,
Statystyk and Meteorolog are those ``analyses build`` runs (``OBSERWATOR_<TOOL>_COMMAND``,
else the tool's name on ``PATH``), looked for once when the app starts: without one only
the stored results of its analyses are served. A station without stored results
lists no analyses; an id asked without stored result is computed on request.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import threading
from collections import Counter, OrderedDict
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import Any, cast

from anyio import to_thread

from obserwator import (
    AnalysisDefinition,
    AnalysisOption,
    AnalysisResult,
    AnalysisSummary,
    analysis_definitions,
    compute_analysis,
    list_analyses,
    read_analysis,
)
from obserwator._jsonable import jsonable
from obserwator._programs import TOOLS, open_program, program_words
from obserwator.exceptions import (
    ObserwatorError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.gui._http import GuiError, etag_of
from obserwator.gui._root import Snapshot
from obserwator.messages import message
from obserwator.store.analyses import WITHHELD
from obserwator.store.analysis_registry import _chain

PROCESSES = 2
"""Computations on request running at a time."""
TIMEOUT_S = 30.0
"""The longest computation of one id [s]."""
RESULTS = 500
"""Results computed on request kept in memory."""
BUSY_S = 10
"""The ``Retry-After`` of a computation that finds the queue full."""

DEFINITIONS: Mapping[str, AnalysisDefinition] = {
    definition.id: definition for definition in analysis_definitions()
}
"""The registry of the stored analyses by id, in registry order."""


def definition_of(analysis: str) -> AnalysisDefinition:
    """
    The registry's definition of an id.

    Raises
    ------
    GuiError
        ``not_found`` for an id that is not in the registry.
    """
    found = DEFINITIONS.get(analysis)
    if found is None:
        raise GuiError(
            "not_found",
            message("gui.errors.no_analysis", analysis=analysis[:200]),
            details={"option": "analysis", "value": analysis[:200]},
        )
    return found


def overridable(definition: AnalysisDefinition) -> dict[str, AnalysisOption]:
    """
    The options a person may change for an id, its own before its dependencies'.

    An option of an analysis it depends on is passed on to that analysis, unless the
    id keeps it fixed (``locked``), as `compute_analysis` does.
    """
    chain = [
        definition,
        *(item for item in _chain(definition) if item.id != definition.id),
    ]
    found: dict[str, AnalysisOption] = {}
    for item in chain:
        locked = () if item is definition else definition.locked
        for option in item.overridable:
            if option.name not in locked:
                found.setdefault(option.name, option)
    return found


def option_schema(option: AnalysisOption) -> dict[str, object]:
    """An option as ``api/analyses`` shows it: its type and the bounds it has."""
    found: dict[str, object] = {"type": option.type}
    if option.items is not None:
        found["items"] = option.items
    if option.enum:
        found["enum"] = list(option.enum)
    for name in (
        "minimum",
        "maximum",
        "exclusive_minimum",
        "exclusive_maximum",
        "min_items",
        "max_items",
    ):
        bound = getattr(option, name)
        if bound is not None:
            found[name] = bound
    return found


def _names(value: object) -> object:
    """An envelope's ``inputs`` with each absolute path written as its file name (ADR-013 D4)."""
    if isinstance(value, Mapping):
        return {key: _names(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_names(item) for item in value]
    if isinstance(value, str) and os.path.isabs(value):
        return Path(value).name
    return value


def document(result: AnalysisResult | AnalysisSummary) -> dict[str, Any]:
    """
    The JSON document of a stored or computed analysis (``obserwator-analysis/1``).

    A program's envelope echoes the absolute paths of the series files it read, in a
    scratch directory of the server: only their file names are shown (ADR-013 D4).
    """
    found = cast(dict[str, Any], jsonable(result))
    envelope = found.get("envelope")
    if isinstance(envelope, dict) and "inputs" in envelope:
        found["envelope"] = {**envelope, "inputs": _names(envelope["inputs"])}
    return found


def _absent(exc: ObserwatorStoreError) -> bool:
    """Whether a store error says that nothing is stored (no version, no station, no id)."""
    return exc.code == "not_found" and (exc.details or {}).get("reason") != WITHHELD


class Analyses:
    """
    The analyses of the stations of one data root.

    The programs are looked for once, when the app starts (`program_words`): without
    one the app computes none of its analyses, as its session says, even if the
    setting names a program later.

    Parameters
    ----------
    root : Path
        The data root, read only.
    queue : int, optional
        The most computations waiting for one of the `PROCESSES` places, at most half
        of them (at least one) of one client.
    """

    def __init__(self, root: Path, *, queue: int = 32) -> None:
        self.root = root
        self._queue = queue
        self._waiting: Counter[str] = Counter()
        self._missing: dict[str, ObserwatorError] = {}
        for tool in TOOLS.values():
            try:
                program_words(tool)
            except ObserwatorError as exc:
                self._missing[tool.id] = exc
        self._versions: Mapping[str, str | None] | None = None
        self._asking = threading.Lock()
        self._results: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._running: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._slots: asyncio.Semaphore | None = None

    def found(self, tool: str) -> bool:
        """Whether the program of a tool was found when the app started."""
        return tool not in self._missing

    def versions(self) -> Mapping[str, str | None]:
        """
        The version of each program by tool, asked once.

        None for a program that is not there or cannot compute the analyses.
        """
        with self._asking:
            if self._versions is None:
                self._versions = {tool: self._version(tool) for tool in TOOLS}
            return self._versions

    def _version(self, tool: str) -> str | None:
        if not self.found(tool):
            return None
        try:
            return open_program(TOOLS[tool]).version
        except ObserwatorError:
            return None

    def list(self, station: str) -> tuple[dict[str, Any], ...]:
        """
        The stored analyses of a station, each with the options a person may change.

        Returns
        -------
        tuple of dict
            ``obserwator-analysis-summary/1`` in registry order; empty when the data
            root has no analyses of the station's provider or none of the station.
        """
        try:
            summaries = list_analyses(root=self.root, station=station)
        except ObserwatorStoreError as exc:
            if _absent(exc):
                return ()
            raise
        return tuple(
            {
                **document(summary),
                "overridable": {
                    name: option_schema(option)
                    for name, option in overridable(
                        definition_of(summary.analysis)
                    ).items()
                },
            }
            for summary in summaries
        )

    def overrides(self, analysis: str, query: Mapping[str, str]) -> dict[str, Any]:
        """
        A person's options of an id, typed and checked against the registry (ADR-013 D4).

        Raises
        ------
        GuiError
            ``not_found`` for an unknown id.
        ObserwatorValidationError
            For an option the id (or an analysis it depends on) does not let change
            (``details.allowed``), or a value of the wrong type or outside its bounds.
        """
        definition = definition_of(analysis)
        allowed = overridable(definition)
        checked: dict[str, Any] = {}
        for name, value in query.items():
            option = allowed.get(name)
            if option is None:
                names = sorted(allowed)
                raise ObserwatorValidationError(
                    message(
                        "analyses.option_not_overridable",
                        option=name,
                        analysis=definition.id,
                        allowed=", ".join(names) or message("common.none"),
                    ),
                    details={"option": name, "allowed": names},
                )
            checked[name] = option.check(value)
        return checked

    def stored(self, station: str, analysis: str) -> dict[str, Any] | None:
        """The stored result of an id, or None when the data root has none."""
        try:
            return document(
                read_analysis(root=self.root, station=station, analysis=analysis)
            )
        except ObserwatorStoreError as exc:
            if _absent(exc):
                return None
            raise

    async def get(
        self,
        snapshot: Snapshot,
        station: str,
        analysis: str,
        overrides: Mapping[str, Any],
        *,
        client: str = "",
    ) -> tuple[dict[str, Any], str]:
        """
        One id of a station: the stored result, else one computed now.

        Parameters
        ----------
        snapshot : Snapshot
            The data root's current versions.
        station : str
            The station.
        analysis : str
            The id.
        overrides : Mapping
            Checked overrides (`overrides`); empty for the stored result.
        client : str, optional
            Who asks: the client's address, whose waiting computations are counted.

        Returns
        -------
        tuple of (dict, str)
            The ``obserwator-analysis/1`` result with ``source`` (``stored`` or
            ``computed``), and its ETag.

        Raises
        ------
        ObserwatorError
            ``not_found`` for an id that does not apply, ``missing_dependency``
            without a program the id needs when the app started, ``source_unavailable``
            when it fails or exceeds `TIMEOUT_S`, ``data_error`` when an analysis
            the id takes a number from gave none, ``rate_limited``
            (``details.retry_after``) when too many computations wait.
        """
        definition = definition_of(analysis)
        if not overrides:
            stored = await to_thread.run_sync(self.stored, station, analysis)
            if stored is not None:
                return {**stored, "source": "stored"}, etag_of(
                    "stored", stored.get("analyses_version"), station, analysis
                )
        needed = sorted({item.program for item in _chain(definition)})
        for tool in needed:
            missing = self._missing.get(tool)
            if missing is not None:
                raise ObserwatorError(
                    missing.detail,
                    code=missing.code,
                    details=missing.details,
                    hint=missing.hint,
                )
        versions = await to_thread.run_sync(self.versions)
        key = etag_of(
            "computed",
            snapshot.key,
            station,
            analysis,
            dict(overrides),
            [versions[tool] for tool in needed],
        )
        with self._lock:
            hit = self._results.get(key)
            if hit is not None:
                self._results.move_to_end(key)
                return hit, key
        running = self._running.get(key)
        if running is None:
            running = asyncio.get_running_loop().create_future()
            self._running[key] = running
            try:
                result = await self._compute(station, analysis, overrides, client)
            except BaseException as exc:
                running.set_exception(exc)
                running.exception()  # retrieved: no warning when nobody else waits
                raise
            finally:
                self._running.pop(key, None)
            running.set_result(result)
            with self._lock:
                self._results[key] = result
                while len(self._results) > RESULTS:
                    self._results.popitem(last=False)
            return result, key
        return await asyncio.shield(running), key

    @contextlib.asynccontextmanager
    async def _slot(self, client: str) -> AsyncIterator[None]:
        """One of the `PROCESSES` places, waited for in a queue of a bounded length."""
        if self._slots is None:
            self._slots = asyncio.Semaphore(PROCESSES)
        if self._slots.locked() and (
            self._waiting.total() >= self._queue
            or self._waiting[client] >= max(1, self._queue // 2)
        ):
            raise ObserwatorError(
                message("gui.errors.analyses_busy", seconds=BUSY_S),
                code="rate_limited",
                details={"reason": "analyses_busy", "retry_after": BUSY_S},
            )
        self._waiting[client] += 1
        try:
            await self._slots.acquire()
        finally:
            self._waiting[client] -= 1
            self._waiting += Counter()  # forgets the clients that wait for nothing
        try:
            yield
        finally:
            self._slots.release()

    async def _compute(
        self, station: str, analysis: str, overrides: Mapping[str, Any], client: str
    ) -> dict[str, Any]:
        async with self._slot(client):
            result = await to_thread.run_sync(
                lambda: compute_analysis(
                    self.root,
                    station=station,
                    analysis=analysis,
                    options=dict(overrides) or None,
                    timeout=TIMEOUT_S,
                )
            )
        return {**document(result), "source": "computed"}
