"""
Records of use: what a server served of a provider's data, per UTC day and dataset.

Point 2.6 of the Copernicus Marine licence asks whoever passes its products on to
"maintain such records to document and trace use of Copernicus Marine Service Products"
(ADR-047, Nogat DEV-20.14). A provider whose adapter sets
`obserwator.providers.base.ProviderAdapter.use_records` (Copernicus Marine) has what
an Obserwator server serves of it counted, per UTC day and dataset, in three numbers:

- ``series``: an answer of ``series read``, ``series summary``, ``series select`` or
  ``profiles read`` of such a dataset, and of the GUI's routes that show a station's
  series (its series, the hours of its chart, the hand-off to Hydrolog);
- ``files``: every file a server writes from such data: an answer of ``series
  export``, ``series hec`` or ``store export`` of such a dataset, and the GUI's
  downloads of a station's series file and of its table (CSV);
- ``analyses``: an answer of ``analyses read|compute|export`` of a station of
  such a provider, and of the GUI's routes of one analysis or of a station's file of
  analyses, counted under ``<key_prefix>.analyses`` (the slot of its stored analyses).

The servers are the REST API (`obserwator.api.routes.commands`; MCP over HTTP calls
its routes, so each of its tool calls counts there once) and the GUI's private API
(`obserwator.gui`). Only a successful answer counts: an envelope ``ok`` or
``partial``, of the GUI a ``200`` (not a ``304``, not an error). The CLI, the library
and MCP over stdio count nothing: they are no instance serving others.

Nothing of a client is kept: no address, no user agent, no time finer than the UTC
day, no option but the dataset. The records are not the access log, deleted after 14
days (Nogat DEV-12.6): they stay for as long as the operator keeps them.

The file is ``<data_dir>/obserwator/use-records.jsonl``, one JSON object per UTC day
in date order, its datasets in key order::

    {"date": "2026-12-06", "datasets": {"xx.cmems.tide_gauge_hourly":
     {"series": 3, "files": 0, "analyses": 0}}}

The counts are kept in memory (`UseRecords.count`, thread-safe) and added to their
day's line every `FLUSH_INTERVAL_S` and at shutdown (`UseRecords.flush`): the file is
read and rewritten whole, a temporary file renamed over it, under the lock of
``use-records.lock`` beside it (POSIX ``flock``), so the REST API and the GUI, two
processes, and a restart add to the same line and a reader never sees half a file. A
write that fails keeps the counts in memory for the next one. A server whose
directory overlaps one of its roots keeps the counts in memory only (`for_server`),
as the GUI keeps its statistics.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path, PurePath
from typing import Literal, get_args

from obserwator import _environment as environment
from obserwator.config import settings
from obserwator.datasets import datasets, get_dataset, get_provider, providers
from obserwator.exceptions import ObserwatorError
from obserwator.instance import provider_of_code
from obserwator.messages import message

if sys.platform != "win32":
    import fcntl

_LOG = logging.getLogger(__name__)

Use = Literal["series", "files", "analyses"]
"""What a server served of a dataset: a series, a file, an analysis."""
USES: tuple[Use, ...] = get_args(Use)
"""The numbers of a dataset in a day's line, in their order."""
USE_RECORDS_FILE = "use-records.jsonl"
"""The records' file in ``<data_dir>/obserwator``."""
FLUSH_INTERVAL_S = 300.0
"""How often the counts are added to the file [s], as the GUI's statistics."""
SERIES_COMMANDS = frozenset(
    {"series read", "series summary", "series select", "profiles read"}
)
"""The catalog commands whose answer is a ``series`` use of their dataset."""
FILE_COMMANDS = frozenset({"series export", "series hec", "store export"})
"""The catalog commands whose answer is a file (``files``) of their dataset's data."""
ANALYSES_COMMANDS = frozenset({"analyses read", "analyses compute", "analyses export"})
"""The catalog commands whose answer is an ``analyses`` use of their station's provider."""


@functools.cache
def recorded_keys() -> frozenset[str]:
    """
    The keys whose uses a server counts: of every provider with ``use_records``.

    Returns
    -------
    frozenset of str
        Each dataset of such a provider and the slot key of its analyses
        (``<key_prefix>.analyses``, `analyses_key`).
    """
    owners = {p.id for p in providers() if p.adapter.use_records}
    return frozenset(
        {d.key for d in datasets() if d.provider in owners}
        | {analyses_key(owner) for owner in owners}
    )


def analyses_key(provider: str) -> str:
    """The key the analyses of a provider's stations are counted under."""
    return f"{get_provider(provider).key_prefix}.analyses"


def station_analyses_key(code: str) -> str | None:
    """The `analyses_key` of a station's provider, by its code; None for no provider."""
    provider = provider_of_code(code)
    return None if provider is None else analyses_key(provider)


def served_use(command: str, options: Mapping[str, object]) -> tuple[Use, str] | None:
    """
    What a successful answer of a catalog command served, to be counted.

    Parameters
    ----------
    command : str
        The catalog command, e.g. ``"series read"``.
    options : mapping
        Its normalized options (`obserwator.commands.validate_command`), ``root``
        included where the server gave it.

    Returns
    -------
    tuple of (str, str) or None
        The use and the key it is counted under; None for an answer that serves
        nothing of a provider with ``use_records`` (another command, another
        provider's dataset, a dataset or a station that cannot be told).
    """
    use: Use
    if command in SERIES_COMMANDS:
        use, key = "series", _stored_dataset(options)
    elif command in FILE_COMMANDS:
        use = "files"
        key = (
            _archive_dataset(options)
            if command == "store export"
            else _stored_dataset(options)
        )
    elif command in ANALYSES_COMMANDS:
        station = options.get("station")
        use = "analyses"
        key = station_analyses_key(station) if isinstance(station, str) else None
    else:
        return None
    return None if key is None or key not in recorded_keys() else (use, key)


def _dataset_key(value: object) -> str | None:
    """The registry key of a dataset's key, slug or alias; None for none."""
    if not isinstance(value, str):
        return None
    try:
        return get_dataset(value).key
    except ObserwatorError:
        return None


def _stored_dataset(options: Mapping[str, object]) -> str | None:
    """
    The dataset of a series or profile answer: ``dataset``, else its version's.

    A version lies at ``series/versions/<slug>/…`` or ``profiles/versions/<slug>/…``
    of the data root; its slug names the dataset.
    """
    found = _dataset_key(options.get("dataset"))
    version = options.get("version_path")
    if found is not None or not isinstance(version, (str, PurePath)):
        return found
    parts = PurePath(version).parts
    for index in range(len(parts) - 2, -1, -1):
        if (
            parts[index] == "versions"
            and index
            and parts[index - 1]
            in (
                "series",
                "profiles",
            )
        ):
            return _dataset_key(parts[index + 1])
    return None


def _archive_dataset(options: Mapping[str, object]) -> str | None:
    """The dataset of an archive version of ``store export``, by its sidecar."""
    from obserwator.store import reader

    version = options.get("version_path")
    if not isinstance(version, (str, PurePath)):
        return None
    path = Path(version).expanduser()
    root = options.get("root")
    if not path.is_absolute() and isinstance(root, (str, PurePath)):
        path = Path(root) / path
    try:
        meta = reader.read_meta(reader._archive_main(path))
    except (ObserwatorError, OSError):
        return None
    return _dataset_key(meta.dataset_key or meta.dataset)


def _utc_day(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).date().isoformat()


def _count(value: object) -> int:
    """A number of a stored line: a whole number from 0, else 0."""
    return value if type(value) is int and value >= 0 else 0


def _overlap(first: Path, second: Path) -> bool:
    """Whether two directories are one or one holds the other, also through links."""
    return any(
        one == other or one in other.parents or other in one.parents
        for one, other in ((first, second), (first.resolve(), second.resolve()))
    )


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    """
    Hold the exclusive ``flock`` of ``path`` (created ``0600``) while the body runs.

    On Windows, without ``flock``, the instance's lock alone orders one process's
    writes.
    """
    # An else block, not code after a return: mypy resolves names only in the
    # branch of the platform it checks, so `fcntl` is no name on Windows.
    if sys.platform == "win32":
        yield
    else:
        handle = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield
        finally:
            os.close(handle)


Counts = dict[str, dict[str, dict[Use, int]]]
"""Counts by UTC day, then by key, then by use."""


class UseRecords:
    """
    A server's records of use, counted in memory and added to their file.

    Parameters
    ----------
    path : Path or None
        The file, ``<data_dir>/obserwator/use-records.jsonl``; None keeps the counts
        in memory only (a server whose directory overlaps a root, a test).
    clock : callable, optional
        Wall-clock time in seconds since the epoch (the UTC day).
    """

    def __init__(
        self, path: Path | None, *, clock: Callable[[], float] = time.time
    ) -> None:
        self.path = path
        self.clock = clock
        self._lock = threading.Lock()  # the counts
        self._io = threading.Lock()  # the file; taken before _lock
        self._pending: Counts = {}
        self._task: asyncio.Task[None] | None = None

    @classmethod
    def for_server(cls) -> UseRecords:
        """
        The records of the REST API: ``<data_dir>/obserwator/use-records.jsonl``.

        In memory only, with one warning, when that directory overlaps the configured
        data or raw root (``OBSERWATOR_ROOT``, ``OBSERWATOR_RAW_ROOT``).
        """
        directory = (settings.data_dir / environment.TOOL).expanduser().absolute()
        for root in (settings.root, settings.raw_root):
            if root is not None and _overlap(directory, root.expanduser().absolute()):
                _LOG.warning(
                    "%s",
                    message("use_records.in_root", path=str(directory), root=str(root)),
                )
                return cls(None)
        return cls(directory / USE_RECORDS_FILE)

    def count(self, key: str, use: Use) -> None:
        """
        Count one use of a dataset (or of a provider's analyses) today, UTC.

        A key of no provider with ``use_records`` (`recorded_keys`) is not counted.

        Parameters
        ----------
        key : str
            The dataset's key, or the `analyses_key` of a provider.
        use : {"series", "files", "analyses"}
            What was served.
        """
        if key not in recorded_keys():
            return
        day = _utc_day(self.clock())
        with self._lock:
            counts = self._pending.setdefault(day, {}).setdefault(
                key, dict.fromkeys(USES, 0)
            )
            counts[use] += 1

    def record(self, command: str, options: Mapping[str, object]) -> None:
        """
        Count the successful answer of a catalog command (`served_use`).

        Parameters
        ----------
        command : str
            The catalog command.
        options : mapping
            Its normalized options.
        """
        found = served_use(command, options)
        if found is not None:
            self.count(found[1], found[0])

    def flush(self) -> None:
        """
        Add the counts to their days' lines of the file, which is rewritten whole.

        Nothing is written while nothing was counted, nor without a file; a write
        that fails is one warning and keeps the counts for the next one.
        """
        if self.path is None:
            return
        with self._io:
            with self._lock:
                pending, self._pending = self._pending, {}
            if not pending:
                return
            try:
                self._write(self.path, pending)
            except OSError as exc:
                _LOG.warning(
                    "%s",
                    message(
                        "use_records.write_failed",
                        path=str(self.path),
                        reason=exc.strerror or str(exc),
                    ),
                )
                with self._lock:
                    for day, keys in pending.items():
                        for key, counts in keys.items():
                            kept = self._pending.setdefault(day, {}).setdefault(
                                key, dict.fromkeys(USES, 0)
                            )
                            for use in USES:
                                kept[use] += counts[use]

    @staticmethod
    def _write(path: Path, pending: Counts) -> None:
        """Merge ``pending`` into the file under its lock: temporary file, then rename."""
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with _locked(path.with_suffix(".lock")):
            try:
                text = path.read_text(encoding="utf-8")
            except FileNotFoundError:
                text = ""
            lines: dict[str, str] = {}
            stored: dict[str, Mapping[str, object]] = {}
            for raw in text.splitlines():
                try:
                    document = json.loads(raw)
                except ValueError:
                    continue
                day = document.get("date") if isinstance(document, dict) else None
                if isinstance(day, str):
                    lines[day] = raw.strip()
                    found = document.get("datasets")
                    stored[day] = found if isinstance(found, dict) else {}
            for day, keys in pending.items():
                merged: dict[str, dict[str, int]] = {}
                for key, counts in stored.get(day, {}).items():
                    given = counts if isinstance(counts, dict) else {}
                    merged[key] = {use: _count(given.get(use)) for use in USES}
                for key, counts in keys.items():
                    kept = merged.setdefault(key, dict.fromkeys(USES, 0))
                    for use in USES:
                        kept[use] += counts[use]
                line = {"date": day, "datasets": dict(sorted(merged.items()))}
                lines[day] = json.dumps(line, separators=(",", ":"))
            data = "".join(f"{lines[day]}\n" for day in sorted(lines))
            handle, temporary = tempfile.mkstemp(
                dir=path.parent, prefix=".use-records-", suffix=".tmp"
            )
            try:
                with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
                    file.write(data)
                    file.flush()
                    os.fsync(file.fileno())
                os.chmod(temporary, 0o600)
                os.replace(temporary, path)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(temporary)
                raise

    # --- lifespan -------------------------------------------------------------------

    async def start(self) -> None:
        """Add the counts to the file every `FLUSH_INTERVAL_S` from now on."""
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_INTERVAL_S)
            await asyncio.to_thread(self.flush)

    async def stop(self) -> None:
        """Stop the periodic writes and add the counts to the file."""
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await asyncio.to_thread(self.flush)
