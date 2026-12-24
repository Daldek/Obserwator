"""
What ``obserwator server`` computes for a page of a station, as the GUI does (ADR-065).

`COMMANDS` are answered from what the server keeps, not by a function that reads the data
root again for each request: one snapshot of the root's current versions (`DataRoot`:
read on the first such request, asked again once a minute, reduced to what the instance
serves) and the computations on request within the GUI's bounds (`Analyses`: two at a
time, 30 s each, ``analyses_queue`` waiting and half of them of one client, the last 500
results in memory); the hours after a station's stored ones come from one `LiveTail`,
which asks a provider at most once per 10 minutes and station. The documents are those of the commands' functions, made by the same
code (`obserwator.store.cards`). Nothing a request gives reaches a shell or a path: a
station is a code of the catalogs, an analysis an id of the registry, its options numbers,
truth values and words the registry lists, and the programs are those of the settings.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from anyio import from_thread

from obserwator.api.caching import pointers, series_pointers
from obserwator.api.front import serves_public
from obserwator.api.instance import served_instance
from obserwator.commands import _envelope
from obserwator.config import settings
from obserwator.datasets import get_dataset
from obserwator.exceptions import ObserwatorError
from obserwator.gui._analyses import Analyses
from obserwator.gui._root import DataRoot
from obserwator.instance import area_document, provider_of_code
from obserwator.messages import message
from obserwator.store.analyses import _assignments
from obserwator.store.analysis_registry import _chain, get_definition
from obserwator.store.cards import (
    StoredHours,
    handoff_document,
    station_card,
    subdaily_document,
    subdaily_stored,
)
from obserwator.store.live_tail import LiveTail, Tail
from obserwator.store.reader import DATA_SCHEMA, store_info
from obserwator.store.served import root_contents, served_catchments
from obserwator.store.snapshot import CATALOG_SLOTS, Snapshot
from obserwator.store.types import CommandResult, StoreInfo

if TYPE_CHECKING:
    from obserwator.gui._catchments import ServedCatchments
    from obserwator.nogat_logging import ServerLog

__all__ = ["COMMANDS", "Computing"]

COMMANDS = frozenset(
    {
        "stations read",
        "series subdaily",
        "series handoff",
        "analyses compute",
        "instance area",
    }
)
"""The commands answered from what the server keeps of its data root and instance."""
TAILS_WAITING = 16
"""How many requests may wait for the one live request of the server at a time."""
TAIL_BUSY_S = 5
"""The ``Retry-After`` of a request that finds `TAILS_WAITING` waiting."""


class Computing:
    """The server's snapshot of its data root and its computations, made when first asked."""

    def __init__(self, log: ServerLog | None = None) -> None:
        self._lock = threading.Lock()
        self._tail = LiveTail(log=log, public=serves_public)
        self._asking = threading.BoundedSemaphore(TAILS_WAITING)
        self._made: tuple[tuple[object, ...], DataRoot, Analyses] | None = None

    def _parts(self, root: Path) -> tuple[DataRoot, Analyses]:
        """What is kept of ``root`` for the instance and the queue in force."""
        instance = served_instance()
        queue = settings.analyses_queue
        key = (root, None if instance is None else instance.key, queue)
        with self._lock:
            if self._made is None or self._made[0] != key:
                data = DataRoot(root, scope=instance)
                self._made = (key, data, Analyses(root, queue=queue))
            return self._made[1], self._made[2]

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
        data, analyses = self._parts(root)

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
        snapshot = _readable(data.snapshot())
        if command == "stations read":
            return _envelope(command, options, station_card(snapshot, station))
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
                    for key in (
                        "variable",
                        "resolution",
                        "first_year",
                        "last_year",
                        "analysis",
                    )
                    if key in given
                },
            ),
        )

    def _info(self, root: Path) -> StoreInfo:
        """`store_info` with contents, those of the kept snapshot, of what is served."""
        info = store_info(root)
        if not info.supported or info.store_schema != DATA_SCHEMA:
            return info
        contents = root_contents(_readable(self.snapshot(root)), served_instance())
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
        """The current versions of ``root`` as the instance serves them."""
        return self._parts(root)[0].snapshot()

    def catchments(self, root: Path) -> ServedCatchments | None:
        """The current catchments served; None without any that can be read."""
        data = self._parts(root)[0]
        snapshot = data.snapshot()
        if served_catchments(snapshot, served_instance()) is None:
            return None
        try:
            return data.catchments(snapshot)
        except ObserwatorError:
            return None

    def programs(self, root: Path) -> Mapping[str, str | None]:
        """The version of each program of the analyses, None for one not usable."""
        return self._parts(root)[1].versions()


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
