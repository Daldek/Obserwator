"""
What ``obserwator server`` computes for a page of a station, as the GUI does (ADR-065).

`COMMANDS` are answered from what the server keeps, not by a function that reads the data
root again for each request: one snapshot of the root's current versions (`DataRoot`:
read by a thread of its own when the server starts, asked again once a minute, reduced to
what the instance serves; a request the first reading outlasts is ``store_unavailable``
with ``Retry-After``) and the computations on request within the GUI's bounds (`Analyses`: two at a
time, 30 s each, ``analyses_queue`` waiting and half of them of one client, the last 500
results in memory); the hours after a station's stored ones come from one `LiveTail`,
which asks a provider at most once per 10 minutes and station. The documents are those of the commands' functions, made by the same
code (`obserwator.store.cards`). Nothing a request gives reaches a shell or a path: a
station is a code of the catalogs, an analysis an id of the registry, its options numbers,
truth values and words the registry lists, and the programs are those of the settings.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import weakref
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from anyio import CapacityLimiter, from_thread

from obserwator.api.caching import pointers, series_pointers
from obserwator.api.front import serves_public
from obserwator.api.instance import served_instance
from obserwator.commands import _envelope, _period_years
from obserwator.config import settings
from obserwator.datasets import get_dataset
from obserwator.exceptions import ObserwatorError
from obserwator.gui._analyses import PROCESSES, Analyses
from obserwator.gui._root import DataRoot, in_thread
from obserwator.instance import Instance, area_document, provider_of_code
from obserwator.messages import message
from obserwator.store.analyses import _assignments
from obserwator.store.analysis_registry import _chain, get_definition
from obserwator.store.cards import (
    StoredHours,
    handoff_document,
    known_station,
    station_card,
    subdaily_document,
    subdaily_stored,
)
from obserwator.store.catchment_map import (
    ServedCatchments,
    catchment_document,
    no_catchments,
)
from obserwator.store.live_tail import LiveTail, Tail
from obserwator.store.reader import DATA_SCHEMA, store_info
from obserwator.store.served import root_contents, served_catchments
from obserwator.store.snapshot import CATALOG_SLOTS, Snapshot
from obserwator.store.types import CommandResult, StoreInfo

if TYPE_CHECKING:
    from obserwator.nogat_logging import ServerLog

__all__ = ["COMMANDS", "Computing", "Kept", "waiting_threads"]

_LOG = logging.getLogger(__name__)

COMMANDS = frozenset(
    {
        "stations read",
        "series subdaily",
        "series handoff",
        "analyses compute",
        "catchments read",
        "instance area",
    }
)
"""The commands answered from what the server keeps of its data root and instance."""
READING_WAIT_S = 20.0
"""How long a request that needs the snapshot waits for the first reading of the root."""
READING_RETRY_S = 30
"""The ``Retry-After`` of a request that the first reading outlasts."""
READING_WAITING = 8
"""How many requests may wait for the first reading; the others are told at once, so that
a reading of minutes never holds the threads of the routes that need no root."""
DESCRIBE_AGAIN_S = 60.0
"""How long the error a description ended with is told before it is made again."""
TAILS_WAITING = 16
"""How many requests may wait for the one live request of the server at a time."""
TAIL_BUSY_S = 5
"""The ``Retry-After`` of a request that finds `TAILS_WAITING` waiting."""
AT_ONCE = 16
"""The threads of the routes of `COMMANDS` beside those that may wait."""

_THREADS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, CapacityLimiter] = (
    weakref.WeakKeyDictionary()
)
"""The threads of the routes of `COMMANDS` of each event loop (each server)."""


def waiting_threads() -> CapacityLimiter:
    """
    The threads the routes of `COMMANDS` run in, apart from those of the other routes.

    As many as may wait for a computation, a provider or the first reading of the root,
    and `AT_ONCE` more: a request that the bounds refuse gets its answer at once.
    """
    loop = asyncio.get_running_loop()
    found = _THREADS.get(loop)
    if found is None:
        waiting = settings.analyses_queue + PROCESSES + TAILS_WAITING + READING_WAITING
        found = _THREADS[loop] = CapacityLimiter(waiting + AT_ONCE)
    return found


@dataclass(frozen=True)
class Kept:
    """
    What the server kept of its data root at one reading, for `Computing.described`.

    Attributes
    ----------
    snapshot : Snapshot
        The current versions, as the instance serves them.
    catchments : ServedCatchments or None
        IMGW-PIB's catchments served, whose L names its release (`shown_lines`); None
        without any that can be read.
    programs : Mapping of str to str or None
        The version of each program of the analyses; None for one that cannot compute.
    """

    snapshot: Snapshot
    catchments: ServedCatchments | None
    programs: Mapping[str, str | None]


class _Reading:
    """
    The data root as the server keeps it for one instance, read by a thread of its own.

    The first reading of a large root takes minutes (the index of every series), so no
    request does it: `begin` starts it, `data` waits for it for a while only, and
    `described` never waits.
    """

    def __init__(self, root: Path, instance: Instance | None, queue: int) -> None:
        self.analyses = Analyses(root, queue=queue)
        self._root = root
        self._instance = instance
        self._lock = threading.Lock()
        self._data: DataRoot | None = None
        self._read = threading.Event()
        self._failed: BaseException | None = None
        self._working = False
        self._waiting = threading.BoundedSemaphore(READING_WAITING)
        self._described: tuple[Snapshot, object, object] | None = None
        self._described_at = 0.0

    def begin(self, describe: Callable[[Kept], object] | None = None) -> None:
        """Read the root and describe it in the background, unless that is being done."""
        with self._lock:
            if self._working:
                return
            self._working = True
        in_thread(partial(self._work, describe))

    def _work(self, describe: Callable[[Kept], object] | None) -> None:
        try:
            if self._data is None:
                data = DataRoot(self._root, scope=self._instance)
                data.snapshot()
                self._data = data
                self._read.set()
            if describe is not None:
                snapshot, programs = self._data.snapshot(), self.analyses.versions()
                made = self._describe(describe, snapshot, programs)
                self._described_at = time.monotonic()
                self._described = (snapshot, programs, made)
        except Exception as exc:
            _LOG.exception("%s", message("api.reading_failed"))
            self._failed = exc
            self._read.set()
        finally:
            with self._lock:
                self._working = False

    def _describe(
        self,
        describe: Callable[[Kept], object],
        snapshot: Snapshot,
        programs: Mapping[str, str | None],
    ) -> object:
        """What ``describe`` makes of a snapshot; an error of the root in its place."""
        assert self._data is not None
        held = None
        with suppress(ObserwatorError):
            if served_catchments(snapshot, self._instance, "IMGW") is not None:
                held = self._data.catchments(snapshot, "IMGW")
        try:
            return describe(Kept(snapshot, held, programs))
        except ObserwatorError as exc:
            return exc

    def data(self) -> DataRoot:
        """The data root once read; ``store_unavailable`` while its first reading lasts."""
        if self._data is None:
            self.begin()
            if self._waiting.acquire(blocking=False):
                try:
                    self._read.wait(READING_WAIT_S)
                finally:
                    self._waiting.release()
        if self._data is None:
            if self._failed is not None:
                failed, self._failed = self._failed, None
                self._read.clear()
                raise failed
            raise ObserwatorError(
                message("api.reading", seconds=READING_RETRY_S),
                code="store_unavailable",
                details={"reason": "reading", "retry_after": READING_RETRY_S},
            )
        return self._data

    def described[T](self, describe: Callable[[Kept], T]) -> T | None:
        """
        The last description, without waiting.

        It is made again behind the requests for a newer snapshot, for other versions of
        the programs and, when it ended with an error, after `DESCRIBE_AGAIN_S`.
        """
        snapshot = None if self._data is None else self._data.kept()
        last = self._described
        failed = last is not None and isinstance(last[2], ObserwatorError)
        if (
            last is None
            or last[0] is not snapshot
            or last[1] is not self.analyses.known_versions()
            or (failed and time.monotonic() - self._described_at >= DESCRIBE_AGAIN_S)
        ):
            self.begin(describe)
        if last is None:
            return None
        if isinstance(last[2], ObserwatorError):
            raise last[2]
        return cast("T", last[2])


class Computing:
    """The server's snapshot of its data root and its computations."""

    def __init__(self, log: ServerLog | None = None) -> None:
        self._lock = threading.Lock()
        self._tail = LiveTail(log=log, public=serves_public)
        self._asking = threading.BoundedSemaphore(TAILS_WAITING)
        self._made: tuple[tuple[object, ...], _Reading] | None = None

    def _reading(self, root: Path) -> _Reading:
        """What is kept of ``root`` for the instance and the queue in force."""
        instance = served_instance()
        queue = settings.analyses_queue
        key = (root, None if instance is None else instance.key, queue)
        with self._lock:
            if self._made is None or self._made[0] != key:
                self._made = (key, _Reading(root, instance, queue))
            return self._made[1]

    def described[T](self, root: Path, describe: Callable[[Kept], T]) -> T | None:
        """
        What ``describe`` made of the snapshot kept, at once: never by a request.

        Parameters
        ----------
        root : Path
            The data root.
        describe : callable
            ``describe(kept)``, run in a thread of the server's own after each new
            snapshot; the same function on every call.

        Returns
        -------
        object or None
            Its last result; None until the first reading of the root has ended.

        Raises
        ------
        ObserwatorError
            The one ``describe`` ended with.
        """
        return self._reading(root).described(describe)

    @staticmethod
    def answers(command: str, options: Mapping[str, object]) -> bool:
        """Whether a request is answered here: `COMMANDS`, and ``store info`` with contents."""
        return command in COMMANDS or (
            command == "store info" and bool(options.get("contents"))
        )

    def run(
        self,
        command: str,
        /,
        *,
        options: Mapping[str, object],
        keep: object = None,
        client: str = "",
    ) -> CommandResult[object]:
        """
        Answer a request `answers` names, as `run_command` would.

        Called in a worker thread of the server's event loop, as every catalog route.

        Parameters
        ----------
        command : str
            The catalog command.
        options : Mapping of str to object
            Its normalized options, ``root`` the server's.
        keep : object, optional
            Ignored: the snapshot holds only what the instance serves.
        client : str, optional
            Who asks (`obserwator.api.front.client_of`), whose waiting computations are
            counted.

        Returns
        -------
        CommandResult
            The envelope with its lines.

        Raises
        ------
        ObserwatorError
            As the command's function; ``rate_limited`` (``details.retry_after``) when
            too many computations wait.
        """
        given = cast("dict[str, Any]", dict(options))
        if command == "instance area":
            return _envelope(command, options, area_document(served_instance()))
        root = given["root"]
        if command == "store info":
            return _envelope(command, options, self._info(root))
        station = given["station"]
        reading = self._reading(root)
        analyses = reading.analyses

        def overrides(name: str) -> dict[str, Any]:
            text = given.get("options")
            return {} if text is None else analyses.overrides(name, _assignments(text))

        if command == "analyses compute":
            name = given["analysis"]
            result: object
            result, _ = from_thread.run(
                partial(
                    analyses.compute,
                    _inputs(root, station, name),
                    station,
                    name,
                    overrides(name),
                    client=client,
                )
            )
            return _envelope(command, options, result)
        data = reading.data()
        snapshot = _readable(data.snapshot())
        if command == "stations read":
            return _envelope(command, options, station_card(snapshot, station))
        if command == "catchments read":
            known_station(snapshot, station)
            served = None
            owner = provider_of_code(station)
            version = served_catchments(snapshot, served_instance(), owner)
            if owner is not None and version is not None:
                served = data.catchments(snapshot, owner)
            if served is None or version is None:
                raise no_catchments()
            document = catchment_document(
                served, station, snapshot.features, version.to_dict()
            )
            return _envelope(command, options, document)
        if command == "series subdaily":
            chart = subdaily_stored(
                snapshot,
                station,
                given.get("start"),
                read=lambda dataset, month: data.series_document(
                    dataset, station, since=month
                )[0],
            )
            document = subdaily_document(snapshot, chart, self._later(chart))
            return _envelope(command, options, document)

        def analyse(name: str) -> dict[str, Any]:
            found, _ = from_thread.run(
                partial(
                    analyses.get,
                    snapshot,
                    station,
                    name,
                    overrides(name),
                    client=client,
                )
            )
            return found

        first_year, last_year = _period_years(given)
        return _envelope(
            command,
            options,
            handoff_document(
                snapshot,
                station,
                read=lambda dataset: data.series_document(dataset, station)[0],
                analyse=analyse,
                **{
                    key: given[key]
                    for key in ("variable", "resolution", "analysis")
                    if key in given
                },
                first_year=first_year,
                last_year=last_year,
            ),
        )

    def _info(self, root: Path) -> StoreInfo:
        """`store_info` with contents, those of the kept snapshot, of what is served."""
        info = store_info(root)
        if not info.supported or info.store_schema != DATA_SCHEMA:
            return info
        contents = root_contents(self.snapshot(root), served_instance())
        return replace(info, contents=contents)

    def _later(self, chart: StoredHours) -> Tail | None:
        """The hours after the stored ones, at most `TAILS_WAITING` requests waiting."""
        if not chart.wants(self._tail.now()):
            return None
        asked = (chart.provider, chart.code, chart.since)
        found = self._tail.cached(*asked)
        if found is not None:
            return found
        if not self._asking.acquire(blocking=False):
            raise ObserwatorError(
                message("api.rate_limited", seconds=TAIL_BUSY_S),
                code="rate_limited",
                details={"retry_after": TAIL_BUSY_S},
            )
        try:
            return self._tail.get(*asked)
        finally:
            self._asking.release()

    def snapshot(self, root: Path) -> Snapshot:
        """
        The current versions of ``root`` as the instance serves them.

        Raises
        ------
        ObserwatorError
            ``store_unavailable`` (``details.reason`` ``reading``,
            ``details.retry_after``) while the first reading lasts; the root's own
            error when a version of it cannot be read.
        """
        return _readable(self._reading(root).data().snapshot())


def _readable(snapshot: Snapshot) -> Snapshot:
    if snapshot.error is not None:
        raise snapshot.error
    return snapshot


def _inputs(root: Path, station: str, analysis: str) -> list[object]:
    """The current versions a computation reads: its result is kept for them."""
    provider = provider_of_code(station)
    keys = {
        key
        for item in _chain(get_definition(analysis))
        for key in item.datasets()
        if get_dataset(key).provider == provider
    }
    catalog = CATALOG_SLOTS.get(provider or "")
    return [
        *(series_pointers(root, key) for key in sorted(keys)),
        pointers(root, () if catalog is None else (catalog,)),
    ]
