"""
Obserwator's data root as a server reads it: its snapshot, kept and asked again.

A server never writes under the root (ADR-013 D5). It reads it only through the public
readers of `obserwator.store` (`obserwator.store.snapshot`, `export_stations`) and asks
again at most once a minute whether a current version changed, so a new ``series build``,
catalog or ``analyses build`` shows without a restart; that read runs in the background,
the requests taking the last snapshot meanwhile. In memory: the station layer of the
current versions, what a page shows of each series index (its ranges without a value
counted, not kept), the most recent series documents (at most 32 and 2 million cells)
and the 4 most recent files of the stations. The chart of „teraz” reads the months of an
hourly series (ADR-031) from the first of its range on (ADR-030's step O6), a document of
its own. The current catchments (ADR-037) are read once per version and catalog of their
provider through `list_catchments` and `read_catchments_index` (`ServedCatchments`). What
a reading found of the indexes stays in ``cache_dir`` (`obserwator.gui._kept_root`), so a
restarted server has its snapshot in seconds and asks the root behind the requests.
`DataRoot.prepare` makes that file without a server, for the first start of a new version
(``obserwator server --prepare``), and `DataRoot.prepared` says what it would read.
"""

from __future__ import annotations

import contextlib
import importlib
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from itertools import chain
from pathlib import Path
from typing import Any, Literal

from obserwator._readers import Readers
from obserwator.datasets import Kind, get_provider
from obserwator.exceptions import ObserwatorError
from obserwator.gui import _kept_root
from obserwator.gui._http import etag_of
from obserwator.gui._kept_root import Reading
from obserwator.instance import Instance
from obserwator.messages import message
from obserwator.store import (
    StationFeature,
    export_stations,
)
from obserwator.store.catchment_map import ServedCatchments, read_served
from obserwator.store.reader import (
    CATCHMENTS,
    _open,
    _slot_location,
    version_trace,
)
from obserwator.store.served import ANALYSES_SLOTS
from obserwator.store.snapshot import (
    Snapshot,
    Version,
    Versions,
    compact,
    profile_datasets,
    read_snapshot,
    read_versions,
    record_years,
    series_datasets,
    series_document,
)

VERSION_TREES = ("stations", "series", "profiles", "analyses", "catchments")
"""The directories of a data root that hold what the snapshot reads."""
RELOAD_AFTER_S = 60.0
"""How long the current versions are trusted before the root is asked again [s]."""
SERIES_DOCUMENTS = 32
"""How many station series documents stay in memory at most."""
SERIES_CELLS = 2_000_000
"""How many cells (`series_cells`) the station series documents in memory hold at most,
30 to 60 bytes each: a synoptic station's whole series (37 variables over 60 years) is
1.2 million cells, a hydrological station's 0.1 million. The most recent document stays
even when it alone is larger."""
STATIONS_FILES = 4
"""How many files of the stations stay in memory (one is a few MB on a full root)."""
StationsFormat = Literal["geojson", "csv"]
"""The formats of `export_stations`."""


def in_thread(job: Callable[[], None]) -> None:
    """Run ``job`` in a daemon thread: the re-read of the root behind the requests."""
    threading.Thread(target=job, name="obserwator-gui-root", daemon=True).start()


def series_cells(document: Mapping[str, Any]) -> int:
    """
    The size of a series document (`DataRoot.series_document`) in cells.

    Its rows times its columns (the date, the hydrological year, each variable's
    values and, of half-years, the period and each variable's dates of extremes), its
    flags and, of hourly series, each run of a tier (three cells).
    """
    columns = 2 + len(document["values"]) + len(document.get("extremes", ()))
    if "period" in document:
        columns += 1
    flags = sum(len(rows) for rows in document["flags"].values())
    tiers = sum(len(runs) for runs in document.get("tiers", {}).values())
    return len(document["dates"]) * columns + flags + 3 * tiers


def _layer_entry(feature: StationFeature, snapshot: Snapshot) -> dict[str, Any]:
    """
    One point of the station layer: what the map, the list and the filters need.

    ``groundwater_kind`` (``bore`` or ``spring``) only of a groundwater object, the one
    kind whose catalog entries carry it; ``platform_types`` (the In Situ TAC's types
    joined by spaces, ``TG`` or ``MO``) and ``profiles`` (the profile datasets holding
    it, ADR-047) only of a sea platform that has them.
    """
    props = feature.properties
    held = snapshot.datasets_of(feature.station_code)
    profiled = snapshot.profiles_of(feature.station_code) if snapshot.profiles else []
    lon, lat = feature.geometry if feature.geometry else (None, None)
    groundwater = props.get("groundwater_kind")
    platform = props.get("platform")
    types = platform.get("types") if isinstance(platform, Mapping) else None
    return {
        "code": feature.station_code,
        "name": props.get("name"),
        "river": props.get("river"),
        "provider": feature.provider,
        "kind": props.get("kind"),
        "meteo_kind": props.get("meteo_kind"),
        **({} if groundwater is None else {"groundwater_kind": groundwater}),
        **({"platform_types": types} if types else {}),
        "active": props.get("active"),
        "location_source": props.get("location_source"),
        "lon": lon,
        "lat": lat,
        "datasets": [d["dataset"] for d in held],
        **({"profiles": [p["dataset"] for p in profiled]} if profiled else {}),
        **record_years([*held, *profiled]),
    }


READER_MODULES = ("pyarrow.parquet", "pyarrow.dataset")
"""What pyarrow imports on its first read of a Parquet file (`import_readers`)."""


def import_readers() -> None:
    """
    Import now what the first read of a station's series would import.

    pyarrow imports its Parquet and dataset modules on its first read of a file, and
    with them pandas when it is installed: about 350 modules, kept for the life of the
    server. Imported during the first request of a series, among the objects of the
    series index it reads (up to 600 MB), they would keep all that memory (`compact`).
    A module pyarrow lacks is left to the read, which manages without it or says so.
    """
    for module in READER_MODULES:
        with contextlib.suppress(ImportError):
            importlib.import_module(module)


@dataclass(frozen=True)
class Prepared:
    """
    What the next start of a server finds of its data root (``obserwator-prepared/1``).

    Attributes
    ----------
    root : Path
        The data root.
    file : Path
        The file in ``cache_dir`` a server starts from (`obserwator.gui._kept_root`).
    ready : bool
        Whether the file is there: a server then answers in seconds, with the versions
        the file has, and looks at the root behind the requests.
    versions : int
        The current versions the root has of what the server serves.
    to_read : int
        Those of them the file does not have: read by `DataRoot.prepare`, or else by the
        server, before its first answer when the file is not there.
    """

    root: Path
    file: Path
    ready: bool
    versions: int
    to_read: int

    def to_dict(self) -> dict[str, Any]:
        """The document ``obserwator-prepared/1``."""
        return {
            "schema": "obserwator-prepared/1",
            "root": str(self.root),
            "file": str(self.file),
            "ready": self.ready,
            "versions": self.versions,
            "to_read": self.to_read,
        }


def _not_prepared(file: Path) -> ObserwatorError:
    return ObserwatorError(
        message("gui.server.root_not_prepared", path=file.parent),
        code="io_error",
        details={"reason": "root_not_kept", "path": str(file.parent)},
    )


class DataRoot:
    """
    The data root, read only, its current versions asked again at most once a minute.

    The first request waits for the first snapshot: made of what an earlier server kept
    of the root (`obserwator.gui._kept_root`), in seconds, else of the root itself. Every
    look at the root after it runs in the background (`snapshot`), so no request waits
    for one; after a start from the kept file the first comes at once. Made, it imports
    what a read of a series needs (`import_readers`).

    Parameters
    ----------
    path : Path
        The root.
    reload_after_s : float, optional
        How long a read of the current versions is trusted [s].
    clock : callable, optional
        Monotonic time in seconds.
    background : callable, optional
        Runs a re-read of the root; a daemon thread by default (`in_thread`).
    scope : Instance or None, optional
        The deployment's ``[obserwator.instance]`` (ADR-025): every read is reduced to
        what it serves (`Instance.reduce`), so the station layer, its ETag and every
        route agree; None serves the whole root but the series under the E-OBS data
        policy (`series_datasets`).
    """

    def __init__(
        self,
        path: Path,
        *,
        reload_after_s: float = RELOAD_AFTER_S,
        clock: Callable[[], float] = time.monotonic,
        background: Callable[[Callable[[], None]], None] = in_thread,
        scope: Instance | None = None,
    ) -> None:
        import_readers()
        self.path = path.expanduser().absolute()
        self._reload_after_s = reload_after_s
        self._clock = clock
        self._background = background
        self._scope = scope
        self._e_obs = scope is not None and scope.e_obs
        self._lock = threading.Lock()
        self._snapshot: Snapshot | None = None
        self._checked_at = -1e18
        self._refreshing = False
        self._versions: Versions | None = None
        self._trace: object = None
        self._series_docs: OrderedDict[tuple[str, ...], tuple[dict[str, Any], int]] = (
            OrderedDict()
        )
        self._series_cells = 0
        self._stations_files: OrderedDict[tuple[str, ...], bytes] = OrderedDict()
        self._docs_lock = threading.Lock()
        self._export_lock = threading.Lock()
        self._served: dict[str, tuple[tuple[str, str], ServedCatchments]] = {}
        self._served_lock = threading.Lock()

    def snapshot(self) -> Snapshot:
        """
        The current versions, read again in the background after a minute.

        Only the first call reads, the kept file or the root itself (the others wait for
        it); later, the call that finds the read older than a minute starts one re-read
        (`background`) and every call takes the last snapshot until that re-read replaces
        it. A first snapshot from the kept file starts one at once.

        Returns
        -------
        Snapshot
            The catalogs, series, station layer and stored analyses' versions;
            ``error`` when the root cannot be read (the GUI then shows the error and
            serves no stations). A new version of stored analyses alone keeps what
            was read of the catalogs and series.
        """
        with self._lock:
            if self._snapshot is None:
                self._snapshot = self._kept_snapshot()
                if self._snapshot is None:
                    self._checked_at = self._clock()
                    self._reread()
                    assert self._snapshot is not None
                    return self._snapshot
            elif (
                self._refreshing
                or self._clock() - self._checked_at < self._reload_after_s
            ):
                return self._snapshot
            self._checked_at = self._clock()
            self._refreshing = True
            last = self._snapshot
        try:
            self._background(self._refresh)
        except BaseException:
            with self._lock:
                self._refreshing = False
            raise
        return self._snapshot or last

    def kept(self) -> Snapshot | None:
        """
        The last snapshot, without waiting for the root; None before the first is read.

        It is asked again in the background as `snapshot` asks.
        """
        return None if self._snapshot is None else self.snapshot()

    def _refresh(self) -> None:
        """One re-read of the root behind the requests (`snapshot`)."""
        try:
            self._reread()
        finally:
            with self._lock:
                self._refreshing = False

    def _kept_snapshot(self) -> Snapshot | None:
        """
        The snapshot of the last reading kept, None without one that can be used.

        The versions are those of that reading: the root is asked only for its marker and
        its catalogs. What was published since shows once the re-read behind it ends.
        """
        kept = _kept_root.load(self._kept_file(), self.path)
        if not kept.slots:
            return None
        try:
            _open(self.path, kind="data")
            versions = self._ask(kept.current, kept.months)
        except ObserwatorError:
            return None
        snapshot = self._read(versions, Reading(self.path, kept, {}))
        if snapshot.error is not None:
            return None
        self._versions = versions
        return self._beside(snapshot, kept.current)

    def _kept_file(self) -> Path:
        """The file that keeps what is read of the root for the datasets served."""
        served = (*series_datasets(self._e_obs), *profile_datasets())
        return _kept_root.file_of(self.path, served)

    def _ask(
        self,
        current: Callable[[str], Version | None],
        months: Callable[[str, str], list[str]] | None = None,
        readers: Readers | None = None,
    ) -> Versions:
        """The current versions of what is served, each asked of ``current``."""
        return read_versions(
            self.path,
            series_datasets(self._e_obs),
            profile_datasets(),
            current=current,
            months=months,
            readers=readers,
        )

    def prepared(self) -> Prepared:
        """
        What `prepare` would read: the directories of the versions are looked at, no file.

        Raises
        ------
        ObserwatorError
            When the root is no data root; ``io_error`` (``details.reason``
            ``root_not_kept``) when ``cache_dir`` cannot be written or lies in it.
        """
        _open(self.path, kind="data")
        place = self._kept_file()
        if not _kept_root.keeps(place, self.path):
            raise _not_prepared(place)
        last = _kept_root.load(place, self.path, use=False)
        readers = Readers(_kept_root.READERS)
        trees = (version_trace(self.path / t, readers=readers) for t in VERSION_TREES)
        found = _kept_root.states(chain.from_iterable(trees))
        kept = _kept_root.earlier(place, self.path, last, found)
        asked: list[bool] = []

        def current(slot: str) -> Version | None:
            if str(_slot_location(self.path, slot)[1]) in found:
                asked.append(kept.holds(slot, found))
            return None

        self._ask(current)
        for slot in ANALYSES_SLOTS.values():
            current(slot)
        for item in CATCHMENTS.values():
            current(item.slot)
        return Prepared(
            self.path, place, bool(last.slots), len(asked), asked.count(False)
        )

    def prepare(self, progress: Callable[[], None] | None = None) -> Prepared:
        """
        Read the root as a server's first start does and keep it for that start.

        Only what the kept file does not hold is read; a call that was stopped goes on
        where it was (`obserwator.gui._kept_root`).

        Parameters
        ----------
        progress : callable, optional
            Called after each file read, in any thread: two for a version of a series
            or of profiles, one for any other.

        Returns
        -------
        Prepared
            What the start finds now.

        Raises
        ------
        ObserwatorError
            As `prepared`, before anything is read, and why the root cannot be read (a
            broken version is named).
        """
        place = self._kept_file()
        if not _kept_root.keeps(place, self.path):
            raise _not_prepared(place)
        self._reread(progress)
        assert self._snapshot is not None
        if self._snapshot.error is not None:
            raise self._snapshot.error
        after = self.prepared()
        if not after.ready:
            raise _not_prepared(place)
        return after

    def _reread(self, progress: Callable[[], None] | None = None) -> None:
        """
        Read the current versions; the catalogs and series again when they changed.

        Nothing is read while no directory of a version changed (`version_trace`) and
        the same datasets are served; when one did, only what the kept file does not hold
        (`Reading`), several files at a time.
        """
        readers = Readers(_kept_root.READERS)
        last = self._snapshot
        # A look once a minute finds the directories in memory: one thread is faster
        looking = readers if self._trace is None else None
        trace = (
            tuple(version_trace(self.path / t, readers=looking) for t in VERSION_TREES),
            series_datasets(self._e_obs),
            profile_datasets(),
        )
        if last is not None and last.error is None and trace == self._trace:
            return
        place = self._kept_file()
        unfinished = _kept_root.partial_of(place)
        had = _kept_root.load(place, self.path)
        found = _kept_root.states(chain.from_iterable(trace[0]))
        reading = Reading(
            self.path,
            _kept_root.earlier(place, self.path, had, found),
            found,
            partial(_kept_root.keep, unfinished, self.path),
            progress,
        )
        try:
            self._take(reading, trace, readers)
        except BaseException:
            reading.stop()
            raise
        known = self._versions
        if known is None:
            reading.stop()
            return
        if (left := reading.left(known, had)) is None or _kept_root.keep(
            place, self.path, left
        ):
            _kept_root.forget(unfinished)

    def _take(self, reading: Reading, trace: object, readers: Readers) -> None:
        """The snapshot of what ``reading`` finds, or why there is none."""
        try:
            _open(self.path, kind="data")
            versions = self._ask(reading.current, readers=readers)
            snapshot, known = self._snapshot, self._versions
            if snapshot is None or versions != known:
                reading.read(versions, readers)
                snapshot = self._read(versions, reading)
                known = versions if snapshot.error is None else None
            if snapshot.error is None:
                snapshot = self._beside(snapshot, reading.current)
        except ObserwatorError as exc:
            self._snapshot, self._versions = Snapshot(error=exc), None
            return
        self._snapshot, self._versions, self._trace = snapshot, known, trace

    @staticmethod
    def _beside(
        snapshot: Snapshot, current: Callable[[str], Version | None]
    ) -> Snapshot:
        """The snapshot with the current analyses and catchments, itself if it has them."""
        analyses = {
            provider: version
            for provider, slot in ANALYSES_SLOTS.items()
            if (version := current(slot)) is not None
        }
        catchments = {
            provider: version
            for provider, item in CATCHMENTS.items()
            if (version := current(item.slot)) is not None
        }
        if snapshot.analyses == analyses and snapshot.catchments == catchments:
            return snapshot
        return replace(snapshot, analyses=analyses, catchments=catchments)

    def _read(self, versions: Versions, reading: Reading) -> Snapshot:
        try:
            snapshot = read_snapshot(
                self.path,
                scope=self._scope,
                versions=versions,
                series_of=reading.series,
                profiles_of=reading.profiles,
            )
        except ObserwatorError as exc:
            return Snapshot(error=exc)
        layer = [
            _layer_entry(feature, snapshot) for feature in snapshot.features.values()
        ]
        scope = () if self._scope is None else (self._scope.key,)
        return replace(
            snapshot,
            layer={"count": len(layer), "stations": layer},
            layer_etag=etag_of("stations", snapshot.key, *scope),
        )

    def series_document(
        self, dataset: str, code: str, *, since: str | None = None
    ) -> tuple[dict[str, Any], str]:
        """
        A station's whole series of a dataset as one columnar document.

        Parameters
        ----------
        dataset : str
            A dataset the snapshot holds.
        code : str
            A station of its index.
        since : str or None, optional
            Of an hourly series, the first month read (``YYYY-MM``): a range of a long
            record reads and keeps only its months (the chart of „teraz”, ADR-030's step O6); None
            reads every month. Ignored for any other series.

        Returns
        -------
        tuple of (dict, str)
            ``dates`` (of an hourly series the UTC hours), ``hydro_year``,
            ``period`` (half-years), ``units``, ``values`` (null = no value),
            ``flags`` (``[[row, flag], …]`` of the flags other than ``value`` and
            ``missing``), ``extremes`` (half-years: ``<V>_start``, ``<V>_end``),
            ``tiers`` and ``versions`` (hourly series: each variable's runs
            ``[first_row, last_row, tier]`` and the months' versions read) and the
            version; and its ETag base.

        Raises
        ------
        KeyError
            When the snapshot holds no such dataset or station.
        """
        snapshot = self.snapshot()
        series = snapshot.series[dataset]
        if code not in series.stations:
            raise KeyError(code)
        since = since if series.months else None
        key: tuple[str, ...] = (dataset, series.version.sha256, code)
        if since is not None:
            key += (since,)
        with self._docs_lock:
            hit = self._series_docs.get(key)
            if hit is not None:
                self._series_docs.move_to_end(key)
                return hit[0], etag_of("series", key)
        document = compact(lambda: series_document(dataset, code, series, since))
        size = series_cells(document)
        with self._docs_lock:
            made = self._series_docs.pop(key, None)
            self._series_cells += size - (0 if made is None else made[1])
            self._series_docs[key] = (document, size)
            while len(self._series_docs) > 1 and (
                len(self._series_docs) > SERIES_DOCUMENTS
                or self._series_cells > SERIES_CELLS
            ):
                _, (_, dropped) = self._series_docs.popitem(last=False)
                self._series_cells -= dropped
        return document, etag_of("series", key)

    def stations_file(
        self,
        fmt: StationsFormat,
        provider: str | None,
        kind: Kind | None,
    ) -> bytes:
        """
        The stations of the current catalogs as `export_stations` writes them.

        Those of a provider whose catalog joins another's stations (CAMELS-PL's of
        IMGW-PIB's gauges, ADR-036) are left out with their catalog, as on the map.

        One export runs at a time (it reads every series index: seconds on a full
        root); the `STATIONS_FILES` most recent stay in memory per current versions.

        Parameters
        ----------
        fmt : {"geojson", "csv"}
            The format.
        provider : str or None
            The provider's stations only; None for every one.
        kind : {"hydro", "meteo", "groundwater", "sea"} or None
            The stations of this kind only; None for every kind.

        Returns
        -------
        bytes
            The file, UTF-8.

        Raises
        ------
        ObserwatorError
            When the root holds no catalog of ``provider`` or no station of ``kind``.
        """
        key = (fmt, provider or "", kind or "", *self.snapshot().key)
        with self._docs_lock:
            hit = self._stations_files.get(key)
            if hit is not None:
                self._stations_files.move_to_end(key)
                return hit
        with self._export_lock:
            with self._docs_lock:
                hit = self._stations_files.get(key)
            if hit is None:
                lines = export_stations(
                    self.path,
                    provider=provider,
                    kind=kind,
                    format=fmt,
                    keep=self._keeps,
                )
                hit = "".join(lines).encode("utf-8")
                with self._docs_lock:
                    self._stations_files[key] = hit
                    while len(self._stations_files) > STATIONS_FILES:
                        self._stations_files.popitem(last=False)
        return hit

    def catchments(self, snapshot: Snapshot, provider: str) -> ServedCatchments | None:
        """
        The current catchments of a provider's gauges, read once per version.

        Read again when the catchments or the provider's catalog change: an instance's
        ``keep`` locates each gauge by its catalog entry (ADR-025, ADR-037).

        Parameters
        ----------
        snapshot : Snapshot
            The snapshot of the request.
        provider : str
            The provider of the gauges.

        Returns
        -------
        ServedCatchments or None
            The version's index and the summaries of the gauges served; None when the
            root holds no catchments.

        Raises
        ------
        ObserwatorError
            When the version differs from its sidecar.
        """
        version = snapshot.catchments.get(provider)
        if version is None:
            return None
        catalog = snapshot.catalogs.get(provider)
        key = (version.sha256, "" if catalog is None else catalog.sha256)
        with self._served_lock:
            kept = self._served.get(provider)
            if kept is None or kept[0] != key:
                keep = None if self._scope is None else self._scope.keeps
                kept = (key, read_served(version.path, self.path, keep))
                self._served[provider] = kept
            return kept[1]

    def _keeps(self, feature: StationFeature) -> bool:
        """Whether the stations file holds a station: its provider's own, served."""
        if get_provider(feature.provider).adapter.joins is not None:
            return False
        return self._scope is None or self._scope.keeps(feature)
