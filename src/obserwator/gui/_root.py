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
its own. The current CAMELS-PL catchments (ADR-037) are read once per version and IMGW-PIB
catalog through `list_catchments` and `read_catchments_index` (`ServedCatchments`).
"""

from __future__ import annotations

import contextlib
import importlib
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

from obserwator.datasets import Kind, get_provider, providers
from obserwator.exceptions import ObserwatorError
from obserwator.gui._catchments import ServedCatchments, read_served
from obserwator.gui._http import etag_of
from obserwator.instance import Instance
from obserwator.store import (
    StationFeature,
    analysis_definitions,
    export_stations,
)
from obserwator.store.reader import CATCHMENTS_PROVIDER, CATCHMENTS_SLOT
from obserwator.store.snapshot import (
    CATALOG_SLOTS,
    Snapshot,
    Version,
    _profile_versions,
    _series_versions,
    _version,
    compact,
    profile_datasets,
    read_snapshot,
    record_years,
    series_datasets,
    series_document,
)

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

ANALYSES_SLOTS: Mapping[str, str] = {
    provider.id: f"analyses:{provider.key_prefix}.analyses"
    for provider in providers()
    if provider.adapter.joins is None
    and {definition.kind for definition in analysis_definitions()}
    & set(provider.adapter.kinds)
}
"""The stored analyses of each provider whose stations an analysis applies to (ADR-016:
hydrological and meteorological ones), as `current_version` names them; none of a
provider of groundwater objects alone (PIG-PIB, ADR-035), which no analysis applies to,
and none of a provider that joins another's stations (CAMELS-PL, ADR-036): its stations
are the other provider's, whose analyses they get."""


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


class DataRoot:
    """
    The data root, read only, its current versions asked again at most once a minute.

    The first read is made on the first request, which waits for it; every later one
    runs in the background (`snapshot`), so no request waits for the root. Made, it
    imports what a read of a series needs (`import_readers`).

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
        self.path = path
        self._reload_after_s = reload_after_s
        self._clock = clock
        self._background = background
        self._scope = scope
        self._e_obs = scope is not None and scope.e_obs
        self._lock = threading.Lock()
        self._snapshot: Snapshot | None = None
        self._checked_at = -1e18
        self._refreshing = False
        self._versions: tuple[tuple[str, str], ...] | None = None
        self._series_docs: OrderedDict[tuple[str, ...], tuple[dict[str, Any], int]] = (
            OrderedDict()
        )
        self._series_cells = 0
        self._stations_files: OrderedDict[tuple[str, ...], bytes] = OrderedDict()
        self._docs_lock = threading.Lock()
        self._export_lock = threading.Lock()
        self._served: tuple[tuple[str, str], ServedCatchments] | None = None
        self._served_lock = threading.Lock()

    def _current(self) -> tuple[tuple[str, str], ...]:
        """
        The slot and SHA-256 of every current version read (the pointers only).

        Of each catalog, series and profiles; of an hourly series and of profiles, of
        each month's version.
        """
        found = []
        for slot in CATALOG_SLOTS.values():
            version = _version(slot, self.path)
            if version is not None:
                found.append((slot, version.sha256))
        for key in series_datasets(self._e_obs):
            found.extend((v.slot, v.sha256) for v in _series_versions(key, self.path))
        for key in profile_datasets():
            found.extend((v.slot, v.sha256) for v in _profile_versions(key, self.path))
        return tuple(found)

    def _analyses(self) -> dict[str, Version]:
        """The current stored analyses of each provider that has them (ADR-016)."""
        return {
            provider: version
            for provider, slot in ANALYSES_SLOTS.items()
            if (version := _version(slot, self.path)) is not None
        }

    def snapshot(self) -> Snapshot:
        """
        The current versions, read again in the background after a minute.

        Only the first call reads the root itself (the others wait for it); later, the
        call that finds the read older than a minute starts one re-read (`background`)
        and every call takes the last snapshot until that re-read replaces it.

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
                self._checked_at = self._clock()
                self._reread()
                assert self._snapshot is not None
                return self._snapshot
            if (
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

    def _refresh(self) -> None:
        """One re-read of the root behind the requests (`snapshot`)."""
        try:
            self._reread()
        finally:
            with self._lock:
                self._refreshing = False

    def _reread(self) -> None:
        """Read the current versions; the catalogs and series again when they changed."""
        try:
            versions = self._current()
            analyses = self._analyses()
            catchments = _version(CATCHMENTS_SLOT, self.path)
        except ObserwatorError as exc:
            self._snapshot, self._versions = Snapshot(error=exc), None
            return
        snapshot, known = self._snapshot, self._versions
        if snapshot is None or versions != known:
            snapshot = self._read()
            known = versions if snapshot.error is None else None
        if snapshot.error is None and (
            snapshot.analyses != analyses or snapshot.catchments != catchments
        ):
            snapshot = replace(snapshot, analyses=analyses, catchments=catchments)
        self._snapshot, self._versions = snapshot, known

    def _read(self) -> Snapshot:
        try:
            snapshot = read_snapshot(self.path, scope=self._scope)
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

    def catchments(self, snapshot: Snapshot) -> ServedCatchments | None:
        """
        The current catchments as the deployment serves them, read once per version.

        Read again when the catchments or IMGW-PIB's catalog change: an instance's
        ``keep`` locates each gauge by its catalog entry (ADR-025, ADR-037).

        Parameters
        ----------
        snapshot : Snapshot
            The snapshot of the request.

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
        version = snapshot.catchments
        if version is None:
            return None
        catalog = snapshot.catalogs.get(CATCHMENTS_PROVIDER)
        key = (version.sha256, "" if catalog is None else catalog.sha256)
        with self._served_lock:
            if self._served is None or self._served[0] != key:
                keep = None if self._scope is None else self._scope.keeps
                self._served = (key, read_served(version.path, self.path, keep))
            return self._served[1]

    def _keeps(self, feature: StationFeature) -> bool:
        """Whether the stations file holds a station: its provider's own, served."""
        if get_provider(feature.provider).adapter.joins is not None:
            return False
        return self._scope is None or self._scope.keeps(feature)
