"""
The analyses of a station: the stored results, and a person's choices on request.

``obserwator analyses build`` stores the result of every analysis of every station
over its whole record in the data root (ADR-016); the GUI lists and shows them
(`list_analyses`, `read_analysis`). With a person's choices (a period, a distribution, a
threshold) it has the analysis computed on the fly (`compute_analysis`,
ADR-013 D7): at most two computations at a time, 30 s each, the result held in this server's
memory only (500 results, per series versions, id, options and versions of the programs) and
never written to the data root or to disk; requests for a result being computed wait for
that computation. A request waits `ANSWER_S` at most, for its place and for the result,
then is told to ask again, while the computation goes on: the next request finds it. At
most ``analyses_queue`` computations wait for a place, half of them
of one client; past that the answer is ``rate_limited``. The programs of Hydrolog,
Statystyk and Meteorolog are those ``analyses build`` runs (``OBSERWATOR_<TOOL>_COMMAND``,
else the tool's name on ``PATH``), looked for once when the app starts: without one only
the stored results of its analyses are served. A station without stored results
lists no analyses; an id asked without stored result is computed on request.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any

from anyio import CapacityLimiter, to_thread

from obserwator import (
    AnalysisDefinition,
    AnalysisResult,
    analysis_definitions,
    compute_analysis,
    list_analyses,
)
from obserwator._programs import TOOLS, known_program, program_words
from obserwator.exceptions import (
    ObserwatorError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.gui._http import GuiError, etag_of
from obserwator.gui._root import in_thread
from obserwator.messages import message
from obserwator.store.analyses import (
    analysis_document,
    nothing_stored,
    stored_analysis,
)
from obserwator.store.analysis_registry import _chain, overridable
from obserwator.store.served import private_inputs, refuse_private
from obserwator.store.snapshot import Snapshot

PROCESSES = 2
"""Computations on request running at a time."""
TIMEOUT_S = 30.0
"""The longest computation of one id [s]."""
RESULTS = 500
"""Results computed on request kept in memory."""
ANSWER_S = 45.0
"""How long a request waits for its result [s], less than a front waits for an answer."""
RUNNING_S = 5
"""The ``Retry-After`` of a request whose result is not there after `ANSWER_S`."""
BUSY_S = 10
"""The ``Retry-After`` of a computation that finds the queue full."""
READS = 4
"""Reads of stored results and questions to the programs running at a time."""
ASK_AGAIN_S = 60.0
"""How long a program that did not answer is taken for unusable before it is asked again."""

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
        self._silent: frozenset[str] = frozenset()
        self._ask_at = 0.0
        self._asking = threading.Lock()
        self._asking_again = False
        self._results: OrderedDict[str, AnalysisResult] = OrderedDict()
        self._lock = threading.Lock()
        self._running: dict[str, asyncio.Task[AnalysisResult]] = {}
        self._slots: asyncio.Semaphore | None = None
        self._threads: CapacityLimiter | None = None

    async def _thread[T](self, function: Callable[[], T]) -> T:
        """
        Run ``function`` in a thread that no other work of the server can take.

        Whoever waits here may hold a thread of the server's common pool (a route of
        ``obserwator server`` does): work that took its thread from that pool too would
        never start once such requests hold all of it.
        """
        if self._threads is None:
            self._threads = CapacityLimiter(PROCESSES + READS)
        return await to_thread.run_sync(function, limiter=self._threads)

    def found(self, tool: str) -> bool:
        """Whether the program of a tool was found when the app started."""
        return tool not in self._missing

    def versions(self) -> Mapping[str, str | None]:
        """
        The version of each program by tool; only the first call waits for the programs.

        None for a program that is not there or cannot compute the analyses, which holds
        until the server starts again, and for one that did not answer (busy, stopped
        at its time limit): that one is asked again behind the requests, at most once
        in `ASK_AGAIN_S`.
        """
        with self._asking:
            if self._versions is None:
                self._ask(dict.fromkeys(TOOLS), TOOLS)
        return self.known_versions() or {}

    def known_versions(self) -> Mapping[str, str | None] | None:
        """`versions` as last known, without waiting; None before the first answer."""
        if self._silent and time.monotonic() >= self._ask_at:
            with self._lock:
                again, self._asking_again = not self._asking_again, True
            if again:
                in_thread(self._ask_silent)
        return self._versions

    def _ask_silent(self) -> None:
        """Ask the programs that did not answer the last time once more."""
        try:
            self._ask(dict(self._versions or {}), self._silent)
        finally:
            self._asking_again = False

    def _ask(self, known: dict[str, str | None], tools: Iterable[str]) -> None:
        """Ask ``tools`` for their versions and keep them beside the ``known`` ones."""
        silent = set()
        for tool in tools:
            if not self.found(tool):
                continue
            try:
                known[tool] = known_program(TOOLS[tool]).version
            except ObserwatorError as exc:
                if exc.code == "source_unavailable":
                    silent.add(tool)
        self._ask_at = time.monotonic() + ASK_AGAIN_S
        if known != self._versions:
            self._versions = known
        self._silent = frozenset(silent)

    def list(self, station: str) -> tuple[dict[str, Any], ...]:
        """
        The stored analyses of a station, each with the options a person may change.

        Returns
        -------
        tuple of dict
            ``obserwator-analysis-summary/1`` in registry order; empty when the data
            root has no analyses of the station's provider or none of the station.
            Empty too where one read a private dataset (`private_inputs`): the analyses
            of a station are public or private together.
        """
        try:
            summaries = list_analyses(root=self.root, station=station)
        except ObserwatorStoreError as exc:
            if nothing_stored(exc):
                return ()
            raise
        private = private_inputs(station)
        if any(
            source.dataset in private for item in summaries for source in item.inputs
        ):
            return ()
        return tuple(analysis_document(summary) for summary in summaries)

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
        """
        The stored result of an id, or None when the data root has none.

        Raises
        ------
        ObserwatorError
            ``not_found`` (``details.reason`` ``private``) for one that read a private
            dataset (`refuse_private`).
        """
        found = stored_analysis(self.root, station, analysis)
        if found is None:
            return None
        read = (source.dataset for source in found.inputs)
        refuse_private(analysis, read, private_inputs(station))
        return analysis_document(found)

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
            As `compute`.
        """
        definition_of(analysis)
        if not overrides:
            stored = await self._thread(partial(self.stored, station, analysis))
            if stored is not None:
                return {**stored, "source": "stored"}, etag_of(
                    "stored", stored.get("analyses_version"), station, analysis
                )
        result, etag = await self.compute(
            snapshot.key, station, analysis, overrides, client=client
        )
        return {**analysis_document(result), "source": "computed"}, etag

    async def compute(
        self,
        versions: object,
        station: str,
        analysis: str,
        overrides: Mapping[str, Any],
        *,
        client: str = "",
    ) -> tuple[AnalysisResult, str]:
        """
        One id of a station computed now, or the result kept of the same computation.

        ``obserwator server`` gives ``analyses compute`` from it too, within the same
        bounds (`obserwator.api.computing`).

        Parameters
        ----------
        versions : object
            What the computation reads (JSON-ready): a result is kept for them.
        station, analysis : str
            The station and the id.
        overrides : Mapping
            Checked overrides (`overrides`).
        client : str, optional
            Who asks: the client's address, whose waiting computations are counted.

        Returns
        -------
        tuple of (AnalysisResult, str)
            The result and its ETag.

        Raises
        ------
        ObserwatorError
            ``not_found`` for an id that does not apply or that a private dataset of
            the station's provider is read for (`refuse_private`), ``missing_dependency``
            without a program the id needs when the app started, ``source_unavailable``
            when it fails or exceeds `TIMEOUT_S`, ``data_error`` when an analysis
            the id takes a number from gave none, ``rate_limited``
            (``details.retry_after``) when too many computations wait
            (``details.reason`` ``analyses_busy``) or when this one is not done within
            `ANSWER_S` (``analysis_running``): it goes on, and a later call has it.
        """
        chain = _chain(definition_of(analysis))
        read = (key for item in chain for key in item.datasets())
        refuse_private(analysis, read, private_inputs(station))
        needed = sorted({item.program for item in chain})
        for tool in needed:
            missing = self._missing.get(tool)
            if missing is not None:
                raise ObserwatorError(
                    missing.detail,
                    code=missing.code,
                    details=missing.details,
                    hint=missing.hint,
                )
        programs = self.known_versions()
        if not programs:
            programs = await self._thread(self.versions)
        key = etag_of(
            "computed",
            versions,
            station,
            analysis,
            dict(overrides),
            [programs[tool] for tool in needed],
        )
        with self._lock:
            hit = self._results.get(key)
            if hit is not None:
                self._results.move_to_end(key)
                return hit, key
        running = self._running.get(key)
        if running is None:
            running = asyncio.create_task(
                self._keep(key, station, analysis, overrides, client)
            )
            self._running[key] = running
        try:
            async with asyncio.timeout(ANSWER_S):
                return await asyncio.shield(running), key
        except TimeoutError:
            if running.done():
                return running.result(), key
        raise ObserwatorError(
            message("gui.errors.analysis_running", seconds=RUNNING_S),
            code="rate_limited",
            details={"reason": "analysis_running", "retry_after": RUNNING_S},
        )

    async def _keep(
        self,
        key: str,
        station: str,
        analysis: str,
        overrides: Mapping[str, Any],
        client: str,
    ) -> AnalysisResult:
        """Compute and keep one result, whether or not the request still waits for it."""
        try:
            result = await self._compute(station, analysis, overrides, client)
            with self._lock:
                self._results[key] = result
                while len(self._results) > RESULTS:
                    self._results.popitem(last=False)
            return result
        finally:
            del self._running[key]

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
    ) -> AnalysisResult:
        async with self._slot(client):
            return await self._thread(
                lambda: compute_analysis(
                    self.root,
                    station=station,
                    analysis=analysis,
                    options=dict(overrides) or None,
                    timeout=TIMEOUT_S,
                )
            )
