"""
What ``obserwator server`` computes for a page of a station, as the GUI does (ADR-065).

`COMMANDS` are answered from what the server keeps, not by a function that reads the data
root again for each request: one snapshot of the root's current versions (`DataRoot`:
read on the first such request, asked again once a minute, reduced to what the instance
serves) and the computations on request within the GUI's bounds (`Analyses`: two at a
time, 30 s each, ``analyses_queue`` waiting and half of them of one client, the last 500
results in memory). The documents are those of the commands' functions, made by the same
code (`obserwator.store.cards`). Nothing a request gives reaches a shell or a path: a
station is a code of the catalogs, an analysis an id of the registry, its options numbers,
truth values and words the registry lists, and the programs are those of the settings.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from typing import Any, cast

from anyio import from_thread

from obserwator.api.caching import pointers, series_pointers
from obserwator.api.instance import served_instance
from obserwator.commands import _envelope
from obserwator.config import settings
from obserwator.datasets import get_dataset
from obserwator.gui._analyses import Analyses
from obserwator.gui._root import DataRoot
from obserwator.instance import provider_of_code
from obserwator.store.analyses import _assignments
from obserwator.store.analysis_registry import _chain, get_definition
from obserwator.store.cards import handoff_document, station_card
from obserwator.store.snapshot import CATALOG_SLOTS, Snapshot
from obserwator.store.types import CommandResult

__all__ = ["COMMANDS", "Computing"]

COMMANDS = frozenset({"stations read", "series handoff", "analyses compute"})
"""The commands answered from what the server keeps of its data root."""


class Computing:
    """The server's snapshot of its data root and its computations, made when first asked."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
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
        Answer one of `COMMANDS`, as `run_command` would.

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
        root, station = given["root"], given["station"]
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
