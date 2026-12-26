"""
The catchments of IMGW-PIB's and ČHMÚ's gauges in the data root (ADR-037, ADR-076).

What follows is CAMELS-PL's; the last paragraph says where CAMELS-CZ differs.

CAMELS-PL's catchment boundaries were made to IMGW-PIB's order: they are the boundaries
of its gauges.
Kartograf fetches them, not Obserwator (ADR-037 C2): its product ``hydro``/``camels``
(Kartograf ADR-062) keeps the two GeoPackages of a release as published, in EPSG:2180,
in the segment ``hydro/pl_camels`` of its store: ``country/pl_catchments.gpkg`` (the
layer ``CAMELS_PL_catchments``) and ``country/pl_gauging-stations.gpkg``
(``CAMELS_PL_gauging_stations``), each with a ``kartograf-meta/1`` sidecar that names
every release with these bytes and the lines S, P and L with the terms line RD.
`build_catchments` reads their current files through Kartograf's read API (the extra
``catchments``: ``kartograf>=0.9.0`` with shapely 2.2, pyproj and pyogrio) and builds
one version of the slot ``catchments:pl.imgw.catchments`` in the data root::

    catchments/versions/imgw_catchments/<label>_<sha8>/
        catchments.json             obserwator-catchments/1: the index (below)
        catchments.json.meta.json   its sidecar, published last
        stations/<code>.geojson     the catchment at full resolution (a GeoJSON geometry)
        map/20/<code>.geojson       the catchment simplified within 20 m, for the map
        map/200/<code>.geojson      and within 200 m, for a map of many catchments

Per gauge (IMGW-PIB's code of nine digits): the polygon in WGS 84 with every vertex of
the source (`DECIMALS` decimals, about 0.1 m; exterior rings counterclockwise, RFC 7946);
two simplified ones for the map (`MAP_TOLERANCES`), in which the outline of a catchment
upstream lies within the one downstream and shares its boundary vertex by vertex
(`_map_outlines`, Obserwator #7); the area on the GRS 1980 ellipsoid; the upstream
gauges: every gauge whose catchment is smaller and lies within this one by at least
`UPSTREAM_OVERLAP` of its own area (measured in EPSG:2180), so nested catchments name
each other one way only; the gauge's name, its water body and its point. An invalid
geometry (the three ring self-intersections of 2.0.0 and 2.1.0) is repaired by GEOS's
``make_valid`` (method ``structure``) with the warning ``catchment_repaired``, its
reason kept in the index.

The version is labelled by the Kartograf version of the catchments (the date of the
first release with their bytes), so one CAMELS-PL content built by one method is one
version: a build whose inputs and method equal the current version's is ``unchanged``
without computing anything. The index names the release read, every release with these
bytes, the Kartograf files read (unit, label, SHA-256, member), the method and the lines
of Kartograf's sidecar with LP, which every list and export carries on: CAMELS-PL's
citation of the release (L), S and P of IMGW-PIB and the terms line RD (Nogat ECO-088),
and LP, „Dane CAMELS-PL zostały przetworzone” (Nogat DEV-20.12, CC BY 4.0 §3(a)(1)(B)):
the build reprojects, repairs and simplifies the boundaries, so its catchments are
processed data, which Kartograf's copy as published is not. L is the full citation the
release's data description asks for (Nogat ECO-100): Kartograf 0.9's sidecar and a
version built by Obserwator 3.4 hold the L of standards 1.2 to 1.5, which `Attribution`
reads as the full L of its release, so a build writes it and a version keeps its bytes
until rebuilt. A version built before LP gains it when read (`CatchmentsIndex.lines`).
Geometry is no statistic: Obserwator computes no number of the data (ECO-059).

`list_catchments` and `export_catchments` read a version (the current one by default):
the summary of each gauge without its geometry, and the GeoJSON or GeoPackage of one
gauge's catchment or of every catchment, with the release and the lines. A server's
instance (ADR-025) keeps the gauges it serves (``keep``): the catchments follow
IMGW-PIB's filter and the area clip.

CAMELS-CZ's catchments of ČHMÚ's gauges (`_COLLECTIONS`) are built by the same code into
the slot ``catchments:cz.chmu.catchments`` (``catchments/versions/chmu_catchments``) from
Kartograf's ``hydro/cz_camels_chmu``: one shapefile in WGS 84, whose five files are one
version (its ADR-076). A gauge's ČHMÚ code comes from the attribute table
(`station_codes`); of two gauges of one station the one with its number is kept, the other
named (``gauge_left_out``). The full outline keeps the published coordinates; overlaps and
the map's outlines are computed in UTM zone 33N. The shapefile names no gauge and gives no
point: ``name``, ``water_body`` and ``point`` are null, and the gauge is located by ČHMÚ's
catalog. The lines are Kartograf's (C, CP and LC) with LCP, the licence CC BY-NC 4.0.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import shutil
import socket
import sqlite3
import struct
import tempfile
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar, Final, Literal, cast, overload

from obserwator._camels_cz import CAMELS_CZ
from obserwator._install import install_command
from obserwator._parsing.camels_cz import station_codes
from obserwator._version import __version__
from obserwator.attribution import Attribution
from obserwator.config import store_root
from obserwator.datasets import get_provider
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.instance import provider_of_code
from obserwator.messages import message, reason
from obserwator.output import FileResult, OutputReport
from obserwator.store.export import (
    _check_cancel,
    _format,
    _needs_output,
    _target,
    _write,
)
from obserwator.store.reader import (
    CATCHMENTS,
    CATCHMENTS_FILE,
    CATCHMENTS_SCHEMA,
    CatchmentsSlot,
    _open,
    current_version,
    read_catalog,
    read_meta,
)
from obserwator.store.types import (
    Cancel,
    Meta,
    Notice,
    NoticeHook,
    PathArg,
    PlanAction,
    Progress,
    ProgressHook,
    StationFeature,
    StoreHandle,
    StorePlan,
)
from obserwator.store.writer import (
    _canonical,
    _cleanup,
    _fsync_dir,
    _publish_dir,
    _utc,
    _validate_slot,
    _write_new,
    lenient_store,
    prepare_store,
    refuse_root,
    root_conflict_plan,
    version_file,
)

__all__ = [
    "DECIMALS",
    "EXPORT_SCHEMA",
    "MAP_TOLERANCES",
    "UPSTREAM_OVERLAP",
    "CatchmentSummary",
    "CatchmentsIndex",
    "CatchmentsReport",
    "build_catchments",
    "check_catchments",
    "export_catchments",
    "list_catchments",
    "read_catchments_index",
]

RootArg = PathArg | StoreHandle

EXPORT_SCHEMA: Final = "obserwator-catchments-export/1"
AREA_METHOD: Final = "ellipsoidal"
"""How the areas of catchments are measured, on GRS 1980 (Nogat DAT-5.3)."""
"""The GeoJSON document of `export_catchments`."""
UPSTREAM_OVERLAP: Final = 0.99
"""The share of a smaller catchment's area within another that makes its gauge upstream."""
MAP_TOLERANCES: Final = (20, 200)
"""The tolerances [m] of the catchments simplified for the map (``map/<tolerance>/``)."""
DECIMALS: Final = 6
"""Decimals of a full catchment's degrees: about 0.1 m."""
MAP_DECIMALS: Final = 5
"""Decimals of a simplified catchment's degrees: about 1 m."""
KARTOGRAF_MARKER: Final = "kartograf-store.json"
"""The marker of a Kartograf store (``kartograf-store/1``)."""
FORMATS: Final = ("geojson", "gpkg")
"""The formats of `export_catchments`; a GeoPackage is a binary file."""
LICENSE_URL: Final = "https://creativecommons.org/licenses/by/4.0/"
"""CC BY 4.0, CAMELS-PL's licence (the Zenodo record of the release)."""
_METHOD: Final = 2
"""The version of the build's method: a change of what it computes raises it (2: the map
outlines of nested catchments share their boundaries, Obserwator #7)."""
_SIDECAR: Final = f"{CATCHMENTS_FILE}.meta.json"
_GEOJSON: Final = ".geojson"
_STEPS: Final = 5
_CANCEL_EVERY: Final = 256
_SNAP: Final = 1.0
"""The distance [m] within which the pieces of the map's coverage snap together (within
the map's 1 m, `MAP_DECIMALS`): slivers between near boundaries close."""
_GEOS: Final = (3, 14, 0)
"""The GEOS of ``shapely.coverage_clean`` (shapely 2.2), which the map outlines need."""
_GPKG_LAYER: Final = "catchments"
_GPKG_METADATA: Final = (
    "<GDALMultiDomainMetadata>\n  <Metadata>\n"
    f'    <MDI key="obserwator_schema">{EXPORT_SCHEMA}</MDI>\n'
    f'    <MDI key="area_method">{AREA_METHOD}</MDI>\n'
    "  </Metadata>\n</GDALMultiDomainMetadata>\n"
)
"""The metadata of the GeoPackage as GDAL writes and reads it."""
_WGS84_WKT: Final = (
    'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,'
    'AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,'
    'AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,'
    'AUTHORITY["EPSG","9122"]],AXIS["Latitude",NORTH],AXIS["Longitude",EAST],'
    'AUTHORITY["EPSG","4326"]]'
)


# --------------------------------------------------------------------------
# The collections
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Collection:
    """
    Where the catchments of one provider's gauges come from and how they are read.

    ``dataset`` and ``segment`` are Kartograf's, ``units`` its units by theme (a
    collection without a file of gauges has ``catchments`` alone), ``fields`` the
    attributes read of each, the gauge's name in the collection first. ``source_crs`` is
    that of the files, ``metric_crs`` the one in metres that overlaps and the map's
    outlines are computed in. ``processed`` is the line of the processing, which every
    build adds (DEV-20.12): it repairs and simplifies the boundaries.
    """

    slot: CatchmentsSlot
    dataset: str
    segment: str
    units: Mapping[str, str]
    fields: tuple[str, ...]
    source_crs: str
    metric_crs: str
    license_id: str
    license_url: str
    processed: Attribution

    @property
    def country(self) -> str:
        """The country of the collection, as Kartograf's command names it."""
        return self.dataset.partition(".")[0]

    def license(self) -> dict[str, str]:
        """The licence as the index and the sidecar name it."""
        terms = get_provider(self.slot.follows).license.terms_url
        found = {"id": self.license_id, "url": self.license_url}
        return found if terms is None else {**found, "terms_url": terms}


_COLLECTIONS: Final[Mapping[str, _Collection]] = {
    item.slot.provider: item
    for item in (
        _Collection(
            slot=CATCHMENTS["IMGW"],
            dataset="pl.camels.camels",
            segment="hydro/pl_camels",
            units={
                "catchments": "country/pl_catchments",
                "gauging_stations": "country/pl_gauging-stations",
            },
            fields=("gauge_id", "gauge_name", "water_body_name"),
            source_crs="EPSG:2180",
            metric_crs="EPSG:2180",
            license_id="CC-BY-4.0",
            license_url=LICENSE_URL,
            processed=Attribution(
                (str(message("legal.camels_processed_attribution")),)
            ),
        ),
        _Collection(
            slot=CATCHMENTS["CHMU"],
            dataset="cz.camelschmu.camels",
            segment="hydro/cz_camels_chmu",
            units={"catchments": "country/cz_catchments"},
            fields=("gauge_id",),
            source_crs="EPSG:4326",
            metric_crs="EPSG:32633",
            license_id="CC-BY-NC-4.0",
            license_url="https://creativecommons.org/licenses/by-nc/4.0/",
            processed=Attribution(
                (str(message("legal.camels_cz_processed_attribution")),)
            ),
        ),
    )
}
"""The collections of the CAMELS family (Nogat ECO-136) by the provider of their gauges."""


def _collection(provider: str) -> _Collection:
    """The collection of a provider's gauges; one without any is refused."""
    found = _COLLECTIONS.get(provider)
    if found is None:
        raise ObserwatorValidationError(
            message(
                "catchments.no_collection",
                provider=provider,
                allowed=", ".join(_COLLECTIONS),
            ),
            details={
                "option": "provider",
                "value": provider,
                "allowed": list(_COLLECTIONS),
            },
        )
    return found


# --------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class CatchmentsReport:
    """
    Result of `build_catchments`: the version built or kept.

    Attributes
    ----------
    status : {"new", "unchanged", "cancelled", "failed"}
        ``new``: a version was published; ``unchanged``: the current version was
        built from the same Kartograf files by the same method.
    version : Path or None
        The version's ``catchments.json``; None when cancelled.
    release : str or None
        The release the catchments were read from (CAMELS-PL ``2.1.0``; CAMELS-CZ's is
        the number of its record, ``17769325``).
    catchments : int
        The catchments of the version, one per gauge.
    gauges : int
        The gauges of the gauging stations file; of CAMELS-CZ, which has none, those of
        the shapefile.
    repaired : tuple of str
        The codes of the gauges whose published geometry was invalid and repaired.
    upstream_pairs : int
        Pairs of a gauge and a gauge upstream of it.
    files : tuple of FileResult, optional
        The version's index as ``files[]`` (DEV-19.19); empty when cancelled.
    provider : str, optional
        The provider of the gauges: ``IMGW`` or ``CHMU``.
    """

    SCHEMA: ClassVar[str] = "obserwator-catchments-report/1"

    status: Literal["new", "unchanged", "cancelled", "failed"]
    version: Path | None
    release: str | None
    catchments: int
    gauges: int
    repaired: tuple[str, ...]
    upstream_pairs: int
    files: tuple[FileResult, ...] = ()
    provider: str = "IMGW"


@dataclass(frozen=True)
class CatchmentSummary:
    """
    One gauge's catchment without its geometry (`list_catchments`).

    Attributes
    ----------
    station_code : str
        The gauge's code: IMGW-PIB's, or the WIGOS identifier of a ČHMÚ gauge.
    name, water_body : str or None
        The gauge's name and its water body, as CAMELS-PL publishes them; None for a
        gauge of CAMELS-CZ, whose shapefile gives neither.
    area_km2 : float
        The catchment's area on the GRS 1980 ellipsoid [km²].
    upstream : tuple of str
        The gauges upstream: their catchments lie within this one (`UPSTREAM_OVERLAP`).
    repaired : str or None
        Why the published geometry was invalid (GEOS's reason) and was repaired; None
        for a valid one.
    release : str
        The release of the collection.
    catchments_version : Path
        The ``catchments.json`` of the version read.
    area_method : str
        How ``area_km2`` is measured: always ``ellipsoidal`` (Nogat DAT-5.3).
    """

    SCHEMA: ClassVar[str] = "obserwator-catchment-summary/1"

    station_code: str
    name: str | None
    water_body: str | None
    area_km2: float
    upstream: tuple[str, ...]
    repaired: str | None
    release: str
    catchments_version: Path
    area_method: str = AREA_METHOD


@dataclass(frozen=True)
class CatchmentsIndex:
    """
    A checked catchments version: its directory, sidecar and index.

    Attributes
    ----------
    directory : Path
        The version directory.
    meta : Meta
        Its sidecar.
    document : Mapping
        Its ``catchments.json`` (``obserwator-catchments/1``).
    """

    directory: Path
    meta: Meta
    document: Mapping[str, Any]

    @property
    def path(self) -> Path:
        """The version's ``catchments.json``."""
        return self.directory / CATCHMENTS_FILE

    @property
    def slot(self) -> CatchmentsSlot:
        """The slot the version is of: its gauges' provider and its collection."""
        return CATCHMENTS[self.document["provider"]]

    @property
    def entries(self) -> Mapping[str, Mapping[str, Any]]:
        """Each gauge's entry, by its code."""
        return cast("Mapping[str, Mapping[str, Any]]", self.document["catchments"])

    @property
    def release(self) -> Mapping[str, Any]:
        """The release read: ``version``, ``record``, ``doi``, ``published``."""
        return cast("Mapping[str, Any]", self.document["release"])

    @property
    def lines(self) -> Attribution:
        """
        The lines of the catchments, in the order of DEV-20.4.

        CAMELS-PL's S, P, L and LP with RD; CAMELS-CZ's C, CP, LC and LCP.

        Kartograf's sidecar lines and LP as the version holds them; a version built
        before LP was added (Obserwator 3.4.0) gains it here, and the L of standards
        1.2 to 1.5 that a version built by Obserwator 3.4 holds is read as the full L of
        its release (`Attribution`, ECO-100), so every list, answer and export of it
        carries the full citation and the line of the processing.
        """
        return (
            Attribution(
                tuple(self.document.get("attribution", ())),
                tuple(self.document.get("terms_notice", ())),
            )
            | _COLLECTIONS[self.slot.provider].processed
        )

    def entry(self, code: str) -> Mapping[str, Any]:
        """
        The entry of a gauge; a gauge without a catchment is ``not_found``.

        Parameters
        ----------
        code : str
            The gauge's code.

        Raises
        ------
        ObserwatorStoreError
            Code ``not_found`` (``details.reason`` ``no_catchment``).
        """
        found = self.entries.get(code)
        if found is None:
            raise ObserwatorStoreError(
                message(
                    "catchments.no_catchment",
                    station=code,
                    source=self.slot.collection,
                    release=self.release["version"],
                ),
                code="not_found",
                details={"option": "station", "value": code, "reason": "no_catchment"},
            )
        return found

    def geometry(self, code: str, tolerance: int | None = None) -> str:
        """
        The GeoJSON geometry of a gauge's catchment, checked against its SHA-256.

        Parameters
        ----------
        code : str
            The gauge's code.
        tolerance : int or None, optional
            One of `MAP_TOLERANCES` for the catchment simplified for the map; None for
            the full one.

        Returns
        -------
        str
            The text of the geometry (compact JSON).

        Raises
        ------
        ObserwatorStoreError
            Code ``not_found`` for a gauge without a catchment.
        ObserwatorDataError
            If the file is missing or differs from its SHA-256; ``io_error`` if it
            cannot be read.
        """
        entry = self.entry(code)
        if tolerance is None:
            relative, digest = f"stations/{code}{_GEOJSON}", entry["sha256"]
        else:
            level = MAP_TOLERANCES.index(tolerance)
            relative = f"map/{tolerance}/{code}{_GEOJSON}"
            digest = entry["map"][level]["sha256"]
        path = self.directory / relative
        content = _read_bytes(path)
        if hashlib.sha256(content).hexdigest() != digest:
            raise _broken(path, message("catchments.checksum_mismatch", name=relative))
        return content.decode("utf-8").rstrip("\n")


# --------------------------------------------------------------------------
# The geometry libraries (extra ``catchments``)
# --------------------------------------------------------------------------


def _missing(module: str) -> ObserwatorError:
    return ObserwatorError(
        message("catchments.needs_extra", module=module),
        code="missing_dependency",
        details={"reason": "catchments_extra"},
        hint=message("catchments.hint_extra", install=install_command("catchments")),
    )


def _libraries() -> SimpleNamespace:
    """
    Kartograf, shapely, pyproj, pyogrio and numpy, or ``missing_dependency``.

    shapely's GEOS must be `_GEOS` or newer: the map needs its ``coverage_clean``.
    """
    try:
        import kartograf
        import numpy
        import pyogrio
        import pyproj
        import shapely
    except ImportError as exc:
        raise _missing(exc.name or str(exc)) from exc
    if shapely.geos_version < _GEOS:
        needed = ".".join(str(part) for part in _GEOS[:2])
        given = f"shapely {shapely.__version__}, GEOS {shapely.geos_version_string}"
        raise _missing(f"GEOS {needed} ({given})")
    return SimpleNamespace(
        kartograf=kartograf,
        numpy=numpy,
        pyogrio=pyogrio,
        pyproj=pyproj,
        shapely=shapely,
    )


# --------------------------------------------------------------------------
# Kartograf's files
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _File:
    """
    One file of a collection's segment of a Kartograf store, with its sidecar.

    ``companions`` are the SHA-256 of the files beside it that belong to it, by name (a
    shapefile's; Kartograf ADR-076).
    """

    theme: str
    path: Path
    unit: str
    label: str
    sha256: str
    member: str | None
    raw: Mapping[str, Any]
    companions: Mapping[str, str]

    def document(self, layer: str) -> dict[str, Any]:
        """The file as the index names it (no path: a store may move)."""
        named = {
            "unit": self.unit,
            "label": self.label,
            "sha256": self.sha256,
            "member": self.member,
            "layer": layer,
        }
        return (
            {**named, "companions": dict(self.companions)} if self.companions else named
        )


@dataclass(frozen=True)
class _Source:
    """What a build reads: the files, the release, the lines and the producer."""

    collection: _Collection
    root: Path
    catchments: _File
    gauges: _File | None
    release: Mapping[str, Any]
    releases: tuple[Mapping[str, Any], ...]
    lines: Attribution
    producer_version: str | None

    def inputs(self) -> dict[str, Any]:
        """The inputs a version is built from: equal inputs give an equal version."""
        found = {"method": _METHOD, "catchments": self.catchments.sha256}
        if self.catchments.companions:
            found["companions"] = dict(self.catchments.companions)
        if self.gauges is not None:
            found["gauging_stations"] = self.gauges.sha256
        return found


def _kartograf_root(lib: SimpleNamespace, kartograf_root: PathArg | None) -> Path:
    """The Kartograf store given, else Kartograf's default store (its DEV-19.2)."""
    if kartograf_root is not None:
        return Path(kartograf_root).expanduser().absolute()
    return Path(lib.kartograf.store_root().root).expanduser().absolute()


def _no_store(collection: _Collection, detail: str) -> ObserwatorStoreError:
    return ObserwatorStoreError(
        detail,
        code="not_found",
        details={"option": "kartograf_root", "reason": "no_camels_files"},
        hint=message(
            "catchments.hint_download",
            source=collection.slot.collection,
            country=collection.country,
        ),
    )


def _companions(path: Path, extra: Mapping[str, Any]) -> dict[str, str]:
    """The SHA-256 of the files that belong to a Kartograf file, by their name."""
    found = extra.get("companions") or []
    try:
        return {str(item["name"]): str(item["sha256"]) for item in found}
    except (KeyError, TypeError) as exc:
        raise ObserwatorDataError(
            message("catchments.kartograf_sidecar_unreadable", path=path),
            details={"path": str(path)},
        ) from exc


def _kartograf_file(
    lib: SimpleNamespace, root: Path, collection: _Collection, theme: str
) -> _File:
    """The current file of ``theme`` in the collection's segment, checked by its sidecar."""
    unit = collection.units[theme]
    try:
        entries = list(
            lib.kartograf.iter_store(root, segment=collection.segment, units=[unit])
        )
    except OSError as exc:
        raise io_error(exc) from exc
    links = [entry for entry in entries if entry.kind == "link"]
    if not links:
        raise _no_store(
            collection,
            message(
                "catchments.no_kartograf_file",
                root=root,
                segment=collection.segment,
                unit=unit,
                source=collection.slot.collection,
            ),
        )
    (link,) = links[:1]
    sidecar = link.sidecar
    if sidecar is None:
        raise ObserwatorDataError(
            message("catchments.kartograf_sidecar_unreadable", path=link.path),
            details={"path": str(link.path)},
        )
    extra = sidecar.extra or {}
    raw = sidecar.raw
    if (
        sidecar.dataset_key != collection.dataset
        or sidecar.horizontal_crs != collection.source_crs
        or not isinstance(extra.get("release"), dict)
        or not isinstance(sidecar.sha256, str)
    ):
        raise ObserwatorDataError(
            message(
                "catchments.kartograf_file_unexpected",
                path=link.path,
                dataset=collection.dataset,
                crs=collection.source_crs,
            ),
            details={"path": str(link.path)},
        )
    version = extra.get("version") or {}
    source = extra.get("source") or {}
    return _File(
        theme,
        Path(link.path),
        unit,
        str(version.get("label") or link.label or ""),
        sidecar.sha256,
        source.get("member") if isinstance(source.get("member"), str) else None,
        raw,
        _companions(Path(link.path), extra),
    )


def _file_lines(file: _File) -> Attribution:
    """The lines of a Kartograf file: its sidecar's, the terms lines apart."""
    extra = file.raw.get("extra") or {}
    attribution = extra.get("attribution")
    terms = extra.get("terms_notice")
    if isinstance(attribution, list) and all(isinstance(x, str) for x in attribution):
        return Attribution(
            tuple(attribution),
            tuple(terms)
            if isinstance(terms, list) and all(isinstance(x, str) for x in terms)
            else (),
        )
    license_ = file.raw.get("license") or {}
    text = license_.get("attribution") if isinstance(license_, dict) else None
    return Attribution.from_lines(text.splitlines() if isinstance(text, str) else ())


def _source(
    lib: SimpleNamespace, collection: _Collection, kartograf_root: PathArg | None
) -> _Source:
    """The files of a collection in a Kartograf store, their release and their lines."""
    root = _kartograf_root(lib, kartograf_root)
    if not root.is_dir():
        raise _no_store(collection, message("catchments.no_kartograf_store", root=root))
    if not (root / KARTOGRAF_MARKER).is_file():
        raise ObserwatorStoreError(
            message(
                "catchments.not_kartograf_store", root=root, marker=KARTOGRAF_MARKER
            ),
            details={"option": "kartograf_root", "reason": "no_marker"},
        )
    catchments = _kartograf_file(lib, root, collection, "catchments")
    gauges = (
        _kartograf_file(lib, root, collection, "gauging_stations")
        if "gauging_stations" in collection.units
        else None
    )
    extra = catchments.raw.get("extra") or {}
    release = cast("Mapping[str, Any]", extra["release"])
    releases = extra.get("releases")
    lines = _file_lines(catchments)
    if gauges is not None:
        lines |= _file_lines(gauges)
    if not lines.attribution:
        raise ObserwatorDataError(
            message("catchments.kartograf_without_lines", path=catchments.path),
            details={"path": str(catchments.path)},
        )
    producer = catchments.raw.get("producer_version") or catchments.raw.get(
        "kartograf_version"
    )
    return _Source(
        collection,
        root,
        catchments,
        gauges,
        release,
        tuple(item for item in releases if isinstance(item, dict))
        if isinstance(releases, list)
        else (release,),
        lines | collection.processed,
        producer if isinstance(producer, str) else None,
    )


# --------------------------------------------------------------------------
# Reading the files
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Layer:
    """
    The features of one file: codes, names, water bodies, geometries.

    ``left_out`` names the gauges of the file that have no code of their own.
    """

    name: str
    codes: tuple[str, ...]
    names: tuple[str | None, ...]
    waters: tuple[str | None, ...]
    geometries: Any
    left_out: tuple[str, ...] = ()


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise io_error(exc) from exc
    return digest.hexdigest()


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _own_code(value: Any, integer: Any) -> str:
    """The IMGW-PIB code of a CAMELS-PL gauge: its number, a short one with its zeros."""
    return (
        f"{int(value):09d}"
        if isinstance(value, int | integer) and value >= 0
        else str(value)
    )


def _table_codes(file: _File, values: Iterable[Any]) -> tuple[list[str], list[str]]:
    """
    The ČHMÚ code of each gauge of CAMELS-CZ, in the order of the shapefile.

    From the attribute table beside it (`station_codes`). A gauge whose station is
    another gauge's has the code ``""``; the second list names those.
    """
    table = file.path.with_suffix(".dbf")
    codes, others = station_codes(_read_bytes(table), filename=table.name)
    names = [CAMELS_CZ.gauge.fullmatch(str(value)) for value in values]
    return [codes.get(found[1], "") if found else "" for found in names], others


def _layer(
    lib: SimpleNamespace,
    collection: _Collection,
    file: _File,
    kinds: tuple[str, ...],
) -> _Layer:
    """
    The one layer of a collection's file, its bytes checked against the sidecar.

    The collection's ``fields`` (the gauge first, then its name and its water body where
    the collection gives them) and the geometries of ``kinds`` in its ``source_crs``;
    anything else is ``data_error``.
    """
    files = {file.path: file.sha256} | {
        file.path.with_name(name): sha256 for name, sha256 in file.companions.items()
    }
    for path, sha256 in files.items():
        if _sha256_of(path) != sha256:
            raise ObserwatorDataError(
                message("catchments.kartograf_file_changed", path=path),
                details={"path": str(path)},
            )
    try:
        layers = [str(row[0]) for row in lib.pyogrio.list_layers(file.path)]
        if len(layers) != 1:
            raise ObserwatorDataError(
                message("catchments.layers", path=file.path, layers=", ".join(layers)),
                details={"path": str(file.path)},
            )
        meta, _, geometries, fields = lib.pyogrio.raw.read(
            file.path,
            layer=layers[0],
            columns=list(collection.fields),
        )
    except ObserwatorError:
        raise
    except Exception as exc:  # pyogrio's errors of a GDAL read
        raise ObserwatorDataError(
            message("catchments.unreadable_layer", path=file.path, reason=reason(exc)),
            details={"path": str(file.path)},
        ) from exc
    columns = [str(name) for name in meta["fields"]]
    if columns != list(collection.fields):
        raise ObserwatorDataError(
            message(
                "catchments.fields",
                path=file.path,
                needed=", ".join(collection.fields),
                fields=", ".join(columns) or "-",
            ),
            details={"path": str(file.path)},
        )
    if meta.get("crs") != collection.source_crs:
        raise ObserwatorDataError(
            message(
                "catchments.crs",
                path=file.path,
                crs=meta.get("crs"),
                needed=collection.source_crs,
            ),
            details={"path": str(file.path)},
        )
    shapely, np = lib.shapely, lib.numpy
    parsed = shapely.from_wkb(geometries)
    left_out: list[str] = []
    if collection.slot.provider == "CHMU":
        given, left_out = _table_codes(file, fields[0])
        held = np.array([bool(code) for code in given], dtype=bool)
        if np.count_nonzero(~held) != len(left_out):
            raise ObserwatorDataError(
                message("camels.bad_code_table", member=file.path.name),
                details={"path": str(file.path)},
            )
        parsed, fields = parsed[held], [column[held] for column in fields]
        given = [code for code in given if code]
    else:
        given = [_own_code(value, np.integer) for value in fields[0]]
    codes: list[str] = []
    for number, (code, geometry) in enumerate(zip(given, parsed, strict=True)):
        if provider_of_code(code) != collection.slot.provider:
            raise ObserwatorDataError(
                message(
                    "catchments.bad_code",
                    path=file.path,
                    row=number,
                    code=code,
                    provider=get_provider(collection.slot.provider).short_name,
                ),
                details={"path": str(file.path)},
            )
        if geometry is None or shapely.is_empty(geometry):
            raise ObserwatorDataError(
                message("catchments.no_geometry", path=file.path, station=code),
                details={"path": str(file.path), "station": code},
            )
        if geometry.geom_type not in kinds:
            raise ObserwatorDataError(
                message(
                    "catchments.geometry_type",
                    path=file.path,
                    station=code,
                    kind=geometry.geom_type,
                ),
                details={"path": str(file.path), "station": code},
            )
        codes.append(code)
    duplicates = sorted({code for code in codes if codes.count(code) > 1})
    if duplicates:
        raise ObserwatorDataError(
            message(
                "catchments.duplicate_codes",
                path=file.path,
                codes=", ".join(duplicates),
            ),
            details={"path": str(file.path)},
        )
    names, waters = (
        tuple(_text(value) for value in fields[at])
        if at < len(fields)
        else (None,) * len(codes)
        for at in (1, 2)
    )
    return _Layer(
        layers[0], tuple(codes), names, waters, parsed, tuple(sorted(left_out))
    )


# --------------------------------------------------------------------------
# The geometry: repair, upstream gauges, WGS 84, areas, the map
# --------------------------------------------------------------------------


def _repair(
    lib: SimpleNamespace, layer: _Layer, on_notice: NoticeHook | None
) -> tuple[Any, dict[str, str]]:
    """Every catchment valid: an invalid one repaired, its GEOS reason kept and noticed."""
    shapely = lib.shapely
    geometries = layer.geometries.copy()
    repaired: dict[str, str] = {}
    for number in lib.numpy.flatnonzero(~shapely.is_valid(geometries)):
        code = layer.codes[number]
        why = str(shapely.is_valid_reason(geometries[number]))
        fixed = shapely.make_valid(
            geometries[number], method="structure", keep_collapsed=False
        )
        if fixed.is_empty or fixed.geom_type not in ("Polygon", "MultiPolygon"):
            raise ObserwatorDataError(
                message("catchments.not_repairable", station=code, reason=why),
                details={"station": code},
            )
        geometries[number] = fixed
        repaired[code] = why
        if on_notice is not None:
            on_notice(
                Notice(
                    "warning",
                    "catchment_repaired",
                    message(
                        "catchments.repaired",
                        station=code,
                        name=layer.names[number] or code,
                        reason=why,
                    ),
                )
            )
    return geometries, repaired


def _valid(lib: SimpleNamespace, geometries: Any) -> Any:
    """The geometries after a projection, which may cross edges that only touched."""
    shapely = lib.shapely
    broken = lib.numpy.flatnonzero(~shapely.is_valid(geometries))
    if len(broken):
        geometries = geometries.copy()
        geometries[broken] = shapely.make_valid(
            geometries[broken], method="structure", keep_collapsed=False
        )
    return geometries


def _clipped(lib: SimpleNamespace, geometry: Any, box: Sequence[float]) -> Any:
    """The part of ``geometry`` within a box, valid (``clip_by_rect`` may give none)."""
    shapely = lib.shapely
    part = shapely.clip_by_rect(geometry, *box)
    if part.is_empty or shapely.is_valid(part):
        return part
    return shapely.make_valid(part, method="structure", keep_collapsed=False)


def _overlap(lib: SimpleNamespace, first: Any, second: Any) -> float:
    """The area both geometries cover; on a GEOS topology failure, on a 1 mm grid."""
    shapely = lib.shapely
    try:
        return float(shapely.area(shapely.intersection(first, second)))
    except shapely.errors.GEOSException:
        return float(shapely.area(shapely.intersection(first, second, grid_size=1e-3)))


def _upstream(
    lib: SimpleNamespace, geometries: Any, cancel: Cancel | None
) -> list[list[int]] | None:
    """
    The gauges upstream of each gauge: smaller catchments within it by `UPSTREAM_OVERLAP`.

    Measured in the collection's ``metric_crs`` (a ratio of areas, so planar areas do).
    Each candidate pair passes three exact filters before its overlap is computed: the
    boxes, the part of the smaller catchment within the larger one's box (an upper bound
    of the overlap) and then the overlap itself, of the larger catchment clipped to the
    smaller one's box. None when cancelled.
    """
    np, shapely = lib.numpy, lib.shapely
    areas = shapely.area(geometries)
    boxes = shapely.bounds(geometries)
    inner, outer = shapely.STRtree(geometries).query(geometries)
    chosen = (inner != outer) & (areas[outer] > areas[inner])
    inner, outer = inner[chosen], outer[chosen]
    width = np.minimum(boxes[outer, 2], boxes[inner, 2]) - np.maximum(
        boxes[outer, 0], boxes[inner, 0]
    )
    height = np.minimum(boxes[outer, 3], boxes[inner, 3]) - np.maximum(
        boxes[outer, 1], boxes[inner, 1]
    )
    shared = np.clip(width, 0.0, None) * np.clip(height, 0.0, None)
    chosen = shared >= UPSTREAM_OVERLAP * areas[inner]
    found: list[list[int]] = [[] for _ in range(len(geometries))]
    for count, (small, large) in enumerate(
        zip(inner[chosen].tolist(), outer[chosen].tolist(), strict=True)
    ):
        if count % _CANCEL_EVERY == 0 and cancel is not None and cancel():
            return None
        needed = UPSTREAM_OVERLAP * areas[small]
        if shapely.area(_clipped(lib, geometries[small], boxes[large])) < needed:
            continue
        part = _clipped(lib, geometries[large], boxes[small])
        if _overlap(lib, part, geometries[small]) >= needed:
            found[large].append(small)
    return found


# --------------------------------------------------------------------------
# The map: outlines sharing the boundaries of nested catchments (Obserwator #7)
# --------------------------------------------------------------------------


def _directly_upstream(nested: list[list[int]]) -> list[list[int]]:
    """
    The gauges directly upstream of each gauge.

    Of the gauges upstream of it, those upstream of none of the others.
    """
    found = [set(items) for items in nested]
    direct: list[list[int]] = []
    for items in nested:
        below = set().union(*(found[item] for item in items))
        direct.append(sorted(item for item in items if item not in below))
    return direct


def _reached(direct: list[list[int]]) -> list[list[int]]:
    """Each gauge with every gauge upstream of it reached by `_directly_upstream`."""
    reached: list[list[int]] = []
    for number in range(len(direct)):
        seen, stack = {number}, [number]
        while stack:
            for item in direct[stack.pop()]:
                if item not in seen:
                    seen.add(item)
                    stack.append(item)
        reached.append(sorted(seen))
    return reached


def _groups(direct: list[list[int]]) -> list[list[int]]:
    """The gauges joined by `_directly_upstream`: a catchment and those nested in it."""
    root = list(range(len(direct)))

    def find(item: int) -> int:
        while root[item] != item:
            root[item] = root[root[item]]
            item = root[item]
        return item

    for number, items in enumerate(direct):
        for item in items:
            root[find(item)] = find(number)
    groups: dict[int, list[int]] = {}
    for number in range(len(direct)):
        groups.setdefault(find(number), []).append(number)
    return list(groups.values())


def _without(lib: SimpleNamespace, geometry: Any, others: Any) -> Any:
    """``geometry`` less ``others``; on a GEOS topology failure, on a 1 mm grid."""
    shapely = lib.shapely
    try:
        return shapely.difference(geometry, shapely.union_all(others))
    except shapely.errors.GEOSException:
        return shapely.difference(
            geometry, shapely.union_all(others, grid_size=1e-3), grid_size=1e-3
        )


@dataclass(frozen=True)
class _Arcs:
    """
    A coverage as its arcs, the lines between its nodes: an edge two pieces share once.

    ``rings`` holds each ring of the coverage as its arcs in order (the arc's index in
    ``lines`` and whether the ring runs it forward), ``ring_polygons`` the polygon of
    each ring (its shell first) and ``polygon_pieces`` the piece of each polygon, of
    ``count`` pieces.
    """

    lines: Any
    rings: list[list[tuple[int, bool]]]
    ring_polygons: Any
    polygon_pieces: Any
    count: int


def _arcs(lib: SimpleNamespace, coverage: Any) -> _Arcs:
    """
    A valid coverage cut into arcs at its nodes.

    A node is a vertex of other than two edges: where three pieces meet, where a shared
    edge ends or where a ring touches another. A valid coverage shares an edge vertex
    by vertex, so the two rings along it run one arc, each its own way; a ring without
    a node is one closed arc from its least vertex, the same in both of its rings. Arcs
    that join the same two nodes are cut at their middle vertex: simplified on their
    own, two such arcs could both become the segment between the nodes, and the piece
    between them a ring of no area.
    """
    shapely, np = lib.shapely, lib.numpy
    polygons, polygon_pieces = shapely.get_parts(coverage, return_index=True)
    held = ~shapely.is_empty(polygons)  # snapping may leave a part of no area
    polygons, polygon_pieces = polygons[held], polygon_pieces[held]
    rings, ring_polygons = shapely.get_rings(polygons, return_index=True)
    coordinates, ring_of = shapely.get_coordinates(rings, return_index=True)
    vertices, vertex = np.unique(coordinates, axis=0, return_inverse=True)
    vertex = vertex.reshape(-1)
    within = ring_of[1:] == ring_of[:-1]
    first, second = vertex[:-1][within], vertex[1:][within]
    size = len(vertices)
    edges = np.unique(np.minimum(first, second) * size + np.maximum(first, second))
    degree = np.bincount(np.concatenate([edges // size, edges % size]), minlength=size)
    node = degree != 2
    starts = np.flatnonzero(np.r_[True, ~within]).tolist()
    known: dict[bytes, int] = {}
    lines: list[Any] = []
    runs: list[list[tuple[int, bool]]] = []
    for start, end in zip(starts, [*starts[1:], len(vertex)], strict=True):
        ring = vertex[start : end - 1]
        cuts = np.flatnonzero(node[ring])
        if not len(cuts):
            cuts = np.array([int(np.argmin(ring))])
        ring = np.roll(ring, -int(cuts[0]))
        closed = np.append(ring, ring[0])
        run: list[tuple[int, bool]] = []
        for head, tail in pairwise([*(cuts - cuts[0]).tolist(), len(ring)]):
            arc = closed[head : tail + 1]
            forward = bool(arc[0] < arc[-1] or (arc[0] == arc[-1] and arc[1] < arc[-2]))
            line = arc if forward else arc[::-1]
            key = line.tobytes()
            if key not in known:
                known[key] = len(lines)
                lines.append(line)
            run.append((known[key], forward))
        runs.append(run)
    ends = [(int(line[0]), int(line[-1])) for line in lines]
    parallel = {pair for pair in ends if pair[0] != pair[1] and ends.count(pair) > 1}
    parts: list[list[int]] = []
    cut: list[Any] = []
    for line, pair in zip(lines, ends, strict=True):
        middle = len(line) // 2 if pair in parallel and len(line) > 2 else 0
        halves = [line[: middle + 1], line[middle:]] if middle else [line]
        parts.append(list(range(len(cut), len(cut) + len(halves))))
        cut.extend(halves)
    arcs = shapely.linestrings(
        vertices[np.concatenate(cut)],
        indices=np.repeat(np.arange(len(cut)), [len(line) for line in cut]),
    )
    return _Arcs(
        arcs,
        [
            [
                (part, forward)
                for index, forward in run
                for part in (parts[index] if forward else parts[index][::-1])
            ]
            for run in runs
        ],
        ring_polygons,
        polygon_pieces,
        len(coverage),
    )


def _simplified(lib: SimpleNamespace, arcs: _Arcs, tolerance: float) -> Any:
    """
    The pieces of a coverage, its arcs simplified together within ``tolerance`` [m].

    One run of GEOS's topology-preserving Douglas–Peucker over every arc: an arc keeps
    its nodes and crosses no other, and an arc two pieces share is simplified once, so
    they still share it. A piece the coverage lost is None.
    """
    shapely, np = lib.shapely, lib.numpy
    lines = shapely.get_parts(
        shapely.simplify(
            shapely.multilinestrings(arcs.lines), tolerance, preserve_topology=True
        )
    )
    coordinates = [shapely.get_coordinates(line) for line in lines]
    rings = []
    for run in arcs.rings:
        chain = np.concatenate(
            [
                (coordinates[index] if forward else coordinates[index][::-1])[:-1]
                for index, forward in run
            ]
        )
        rings.append(np.vstack([chain, chain[:1]]))
    closed = shapely.linearrings(
        np.concatenate(rings),
        indices=np.repeat(np.arange(len(rings)), [len(ring) for ring in rings]),
    )
    polygons = shapely.polygons(closed, indices=arcs.ring_polygons)
    return shapely.multipolygons(
        polygons,
        indices=arcs.polygon_pieces,
        out=np.full(arcs.count, None, dtype=object),
    )


def _map_outlines(
    lib: SimpleNamespace,
    geometries: Any,
    nested: list[list[int]],
    cancel: Cancel | None,
) -> list[Any] | None:
    """
    The catchments simplified for the map, an array of each of `MAP_TOLERANCES`.

    Nested catchments share their boundaries at every level (Obserwator #7). The
    catchments the upstream relation joins, a group, are cut into pieces, each gauge's
    catchment less those of the gauges directly upstream of it (in metres). GEOS cleans
    the pieces into a coverage (``coverage_clean``, snapping within `_SNAP`): where two
    pieces overlap, a sliver of boundaries published apart, the overlap goes to the
    piece with the longer common border; a gap stays a gap. Each level simplifies the
    edges of the coverage once (`_simplified`), within its tolerance as the whole
    boundary was, and a gauge's outline is the union of its piece and of the pieces
    upstream of it: an outline upstream lies within the one downstream and shares its
    edges vertex by vertex. (Each stored outline rounds its vertices to `MAP_DECIMALS`:
    where the simplification left an outline upstream nearer to the one downstream than
    that, it may come out a fraction of a metre beyond it.) A gauge's outline takes in
    what the catchments upstream of it have outside it (at most 1 % of each,
    `UPSTREAM_OVERLAP`); one whose pieces differ from its catchment by more than 1 % of
    its area (catchments that overlap without being nested; none in CAMELS-PL 2.1.0)
    is simplified on its own. The groups are cleaned and simplified apart, so a
    catchment never changes the outline of one it is not nested with in another group.
    None when cancelled.
    """
    shapely, np = lib.shapely, lib.numpy
    direct = _directly_upstream(nested)
    reached = _reached(direct)
    areas = shapely.area(geometries)
    outlines = [np.full(len(geometries), None, dtype=object) for _ in MAP_TOLERANCES]
    for group in _groups(direct):
        pieces = geometries[group]
        for at, number in enumerate(group):
            if at % _CANCEL_EVERY == 0 and cancel is not None and cancel():
                return None
            if direct[number]:
                pieces[at] = _without(
                    lib, geometries[number], geometries[direct[number]]
                )
        coverage = shapely.coverage_clean(pieces, snapping_distance=_SNAP)
        place = {number: at for at, number in enumerate(group)}
        members = [[place[item] for item in reached[number]] for number in group]
        kept = shapely.area(coverage)
        alone = [
            number
            for number, items in zip(group, members, strict=True)
            if abs(kept[items].sum() - areas[number])
            > (1 - UPSTREAM_OVERLAP) * areas[number]
        ]
        arcs = _arcs(lib, coverage)
        for level, tolerance in zip(outlines, MAP_TOLERANCES, strict=True):
            simplified = _simplified(lib, arcs, tolerance)
            for number, items in zip(group, members, strict=True):
                level[number] = shapely.coverage_union_all(simplified[items])
            if alone:
                level[alone] = shapely.simplify(
                    geometries[alone], tolerance, preserve_topology=True
                )
    return outlines


def _rounded(value: Any, decimals: int) -> Any:
    """The coordinates of a GeoJSON ``mapping`` rounded, as lists."""
    if isinstance(value, tuple | list):
        if value and isinstance(value[0], float | int):
            return [round(float(item), decimals) for item in value]
        return [_rounded(item, decimals) for item in value]
    return value


def _geometry_text(
    lib: SimpleNamespace, geometry: Any, decimals: int
) -> tuple[str, int]:
    """
    A WGS 84 geometry as compact GeoJSON, snapped to its decimals, still valid.

    The exterior rings counterclockwise and the holes clockwise (RFC 7946 3.1.6). With
    the text its vertices, which the map's budget counts (``map[].vertices``).
    """
    shapely = lib.shapely
    snapped = shapely.set_precision(geometry, 10.0**-decimals)
    oriented = shapely.orient_polygons(snapped)
    document = shapely.geometry.mapping(oriented)
    shaped = {
        "type": document["type"],
        "coordinates": _rounded(document["coordinates"], decimals),
    }
    text = json.dumps(shaped, separators=(",", ":"))
    return text, int(shapely.get_num_coordinates(oriented))


@dataclass(frozen=True)
class _Built:
    """A computed version: its index and the text of every geometry file."""

    document: dict[str, Any]
    files: dict[str, bytes]


def _compute(
    lib: SimpleNamespace,
    source: _Source,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> _Built | None:
    """Read, repair, nest, project and simplify; None when cancelled."""
    shapely, np = lib.shapely, lib.numpy

    def progress(step: int, text: str) -> None:
        if on_progress is not None:
            on_progress(Progress(step, _STEPS, "step", "done", text))

    def stopped() -> bool:
        return cancel is not None and cancel()

    def warn(code: str, text: str) -> None:
        if on_notice is not None:
            on_notice(Notice("warning", code, text))

    collection = source.collection
    catchments = _layer(lib, collection, source.catchments, ("Polygon", "MultiPolygon"))
    gauges = (
        None
        if source.gauges is None
        else _layer(lib, collection, source.gauges, ("Point",))
    )
    progress(1, message("catchments.read", count=len(catchments.codes)))
    if stopped():
        return None
    for name in catchments.left_out:
        warn("gauge_left_out", message("camels.gauge_of_other_station", gauge=name))
    if gauges is not None:
        for code in sorted(set(gauges.codes) - set(catchments.codes)):
            warn(
                "gauge_without_catchment",
                message(
                    "catchments.gauge_without_catchment",
                    station=code,
                    source=collection.slot.collection,
                ),
            )
    geometries, repaired = _repair(lib, catchments, on_notice)
    progress(2, message("catchments.repaired_count", count=len(repaired)))
    if stopped():
        return None

    def project(items: Any, source_crs: str, target_crs: str) -> Any:
        if source_crs == target_crs:
            return items
        transformer = lib.pyproj.Transformer.from_crs(
            source_crs, target_crs, always_xy=True
        )
        return shapely.transform(
            items,
            lambda xy: np.column_stack(transformer.transform(xy[:, 0], xy[:, 1])),
        )

    metric = _valid(
        lib, project(geometries, collection.source_crs, collection.metric_crs)
    )
    nested = _upstream(lib, metric, cancel)
    if nested is None:
        return None
    pairs = sum(len(found) for found in nested)
    progress(3, message("catchments.nested", pairs=pairs))
    levels = _map_outlines(lib, metric, nested, cancel)
    if levels is None:
        return None
    wgs84 = project(geometries, collection.source_crs, "EPSG:4326")
    points = (
        {}
        if gauges is None
        else {
            code: [round(float(p.x), DECIMALS), round(float(p.y), DECIMALS)]
            for code, p in zip(
                gauges.codes,
                project(gauges.geometries, collection.source_crs, "EPSG:4326"),
                strict=True,
            )
        }
    )
    geod = lib.pyproj.Geod(ellps="GRS80")
    levels = [project(level, collection.metric_crs, "EPSG:4326") for level in levels]
    files: dict[str, bytes] = {}
    entries: dict[str, dict[str, Any]] = {}
    for number, code in enumerate(catchments.codes):
        if number % _CANCEL_EVERY == 0 and stopped():
            return None
        text, _ = _geometry_text(lib, wgs84[number], DECIMALS)
        full = (text + "\n").encode("utf-8")
        files[f"stations/{code}{_GEOJSON}"] = full
        drawn = []
        for tolerance, level in zip(MAP_TOLERANCES, levels, strict=True):
            text, vertices = _geometry_text(lib, level[number], MAP_DECIMALS)
            data = (text + "\n").encode("utf-8")
            files[f"map/{tolerance}/{code}{_GEOJSON}"] = data
            drawn.append(
                {"sha256": hashlib.sha256(data).hexdigest(), "vertices": vertices}
            )
        # Exterior rings counterclockwise, holes clockwise: pyproj's area is then theirs
        area, _ = geod.geometry_area_perimeter(shapely.orient_polygons(wgs84[number]))
        west, south, east, north = (
            round(float(value), DECIMALS) for value in shapely.bounds(wgs84[number])
        )
        entries[code] = {
            "name": catchments.names[number],
            "water_body": catchments.waters[number],
            "point": points.get(code),
            "area_km2": round(abs(float(area)) / 1e6, 3),
            "bbox": [west, south, east, north],
            "upstream": sorted(catchments.codes[item] for item in nested[number]),
            "repaired": repaired.get(code),
            "parts": int(shapely.get_num_geometries(geometries[number])),
            "vertices": int(shapely.get_num_coordinates(geometries[number])),
            "sha256": hashlib.sha256(full).hexdigest(),
            "map": drawn,
        }
    progress(4, message("catchments.projected", count=len(entries)))
    files_read = {"catchments": source.catchments.document(catchments.name)}
    if source.gauges is not None and gauges is not None:
        files_read["gauging_stations"] = source.gauges.document(gauges.name)
    crs: dict[str, Any] = {"source_crs": collection.source_crs, "crs": "EPSG:4326"}
    if collection.metric_crs != collection.source_crs:
        crs["metric_crs"] = collection.metric_crs
    document: dict[str, Any] = {
        "schema": CATCHMENTS_SCHEMA,
        "provider": collection.slot.provider,
        "source": {
            "producer": "kartograf",
            "producer_version": source.producer_version,
            "dataset": collection.dataset,
            "segment": collection.segment,
            "files": files_read,
        },
        "release": dict(source.release),
        "releases": [dict(item) for item in source.releases],
        "license": collection.license(),
        **source.lines.fields(),
        "method": {
            "version": _METHOD,
            "inputs": source.inputs(),
            **crs,
            "decimals": DECIMALS,
            "map_decimals": MAP_DECIMALS,
            "map_tolerances_m": list(MAP_TOLERANCES),
            "map": (
                "shared boundaries: each catchment less those directly upstream, "
                "a GEOS coverage (coverage_clean) whose edges are simplified once "
                "(TopologyPreservingSimplifier); an outline the union of its pieces"
            ),
            "area": "GRS 1980 ellipsoid",
            "upstream_overlap": UPSTREAM_OVERLAP,
            "repair": "GEOS make_valid, method structure",
            "geos": ".".join(str(part) for part in shapely.geos_version),
        },
        "counts": {
            "catchments": len(entries),
            "gauges": len(entries) + len(catchments.left_out)
            if gauges is None
            else len(gauges.codes),
            "repaired": len(repaired),
            "upstream_pairs": pairs,
        },
        "area_method": AREA_METHOD,
        "catchments": entries,
    }
    return _Built(document, files)


# --------------------------------------------------------------------------
# Versions in the data root
# --------------------------------------------------------------------------


def _broken(path: Path, detail: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("catchments.broken_version", path=path, reason=detail),
        details={"path": str(path)},
    )


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise _broken(path, message("catchments.missing_file")) from exc
    except OSError as exc:
        raise io_error(exc) from exc


def _load(directory: Path, meta: Meta) -> CatchmentsIndex:
    """A version's index, checked against its sidecar and its schema."""
    content = _read_bytes(directory / CATCHMENTS_FILE)
    if hashlib.sha256(content).hexdigest() != meta.sha256:
        raise _broken(
            directory, message("catchments.checksum_mismatch", name=CATCHMENTS_FILE)
        )
    try:
        document = json.loads(content)
    except ValueError as exc:
        raise _broken(directory, reason(exc)) from exc
    if (
        not isinstance(document, dict)
        or document.get("schema") != CATCHMENTS_SCHEMA
        or not isinstance(document.get("catchments"), dict)
        or not isinstance(document.get("release"), dict)
        or document.get("provider") not in _COLLECTIONS
    ):
        raise _broken(directory, message("catchments.unknown_schema"))
    return CatchmentsIndex(directory, meta, document)


def _data_root(root: RootArg | None) -> Path:
    """The data root given, else the default data root (DEV-19.2, ADR-017)."""
    return _open(
        root if root is not None else store_root(kind="data").root, kind="data"
    )


def _current(root: Path, slot: CatchmentsSlot) -> CatchmentsIndex | None:
    """The current version of the slot (`current_version`), checked."""
    if not (root / slot.directory).is_dir():
        return None
    entry = current_version(root, slot=slot.slot)
    if entry is None or entry.version is None or entry.meta is None:
        return None
    return _load(entry.version.parent, entry.meta)


def _version_at(root: RootArg | None, version: PathArg) -> Path:
    """The directory of a version given as its directory, index or sidecar."""
    given = Path(version).expanduser()
    if root is not None and not given.is_absolute():
        given = _data_root(root) / given
    if given.name in (CATCHMENTS_FILE, _SIDECAR):
        given = given.parent
    if not (given / CATCHMENTS_FILE).is_file():
        raise ObserwatorStoreError(
            message("catchments.version_not_found", version=version),
            code="not_found",
            details={"option": "version"},
        )
    return Path(os.path.abspath(given))


def read_catchments_index(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    provider: str = "IMGW",
) -> CatchmentsIndex:
    """
    Read a catchments version: the given one, else the current one of ``root``.

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        A catchments version: its directory, ``catchments.json`` or its sidecar,
        absolute or relative to ``root``. None reads the current version.
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default data root.
    provider : str, optional
        The provider of the gauges whose current version is read; without effect with
        ``version``.

    Returns
    -------
    CatchmentsIndex
        The version, its index checked against its sidecar.

    Raises
    ------
    ObserwatorStoreError
        Code ``not_found`` when the root holds no catchments version or ``version``
        names none; ``store_unavailable`` for no data root (``wrong_root`` for a raw
        root).
    ObserwatorDataError
        If the version differs from its sidecar or its schema is unknown.
    """
    if version is not None:
        directory = _version_at(root, version)
        meta = read_meta(directory / _SIDECAR)
        if meta.extra.get("derived") != "catchments" or meta.dataset not in {
            item.key for item in CATCHMENTS.values()
        }:
            raise _broken(directory, message("catchments.not_catchments_version"))
        return _load(directory, meta)
    slot = _collection(provider).slot
    found = _current(_data_root(root), slot)
    if found is None:
        raise ObserwatorStoreError(
            message(
                "catchments.no_version",
                provider=get_provider(slot.provider).short_name,
            ),
            code="not_found",
            details={"option": "root", "reason": "no_catchments"},
            hint=message("catchments.hint_build", provider=slot.provider),
        )
    return found


def _report(
    status: Literal["new", "unchanged"], index: CatchmentsIndex
) -> CatchmentsReport:
    counts = index.document.get("counts") or {}
    repaired = tuple(
        sorted(code for code, entry in index.entries.items() if entry.get("repaired"))
    )
    return CatchmentsReport(
        status,
        index.path,
        str(index.release.get("version")),
        len(index.entries),
        int(counts.get("gauges", len(index.entries))),
        repaired,
        sum(len(entry.get("upstream", ())) for entry in index.entries.values()),
        (version_file(index.path, status),),
        index.slot.provider,
    )


def _unchanged(current: CatchmentsIndex | None, source: _Source) -> bool:
    """Whether the current version was built from these files by this method."""
    if current is None:
        return False
    method = current.document.get("method") or {}
    return bool(method.get("inputs") == source.inputs())


def _license_notice(slot: CatchmentsSlot, lines: Attribution) -> Notice:
    """The ``license_terms`` notice of the catchments: their lines and terms."""
    return Notice(
        "info", "license_terms", get_provider(slot.follows).license_notice(lines)
    )


def _publish(
    root: Path, built: _Built, source: _Source, on_notice: NoticeHook | None
) -> tuple[Path, bool]:
    """Stage the version's files, then publish it by hard links, the sidecar last."""
    content = _canonical(built.document)
    sha = hashlib.sha256(content).hexdigest()
    label = source.catchments.label or "camels"
    now = datetime.now(UTC)
    lines = source.lines
    collection = source.collection
    meta = {
        "schema": "obserwator-meta/1",
        "producer": "obserwator",
        "producer_version": __version__,
        "dataset": collection.slot.key,
        "country": collection.country.upper(),
        "provider": collection.slot.provider,
        "request": {},
        "license": {
            **collection.license(),
            "attribution": ". ".join(lines.attribution),
        },
        "downloaded_at": _utc(now),
        "sha256": sha,
        "size_bytes": len(content),
        "extra": {
            "version": {"label": label, "label_source": "inputs"},
            "derived": "catchments",
            "catchments_schema": CATCHMENTS_SCHEMA,
            "release": dict(source.release),
            "source": built.document["source"],
            "attribution": list(lines.attribution),
            "terms_notice": list(lines.terms_notice),
        },
    }
    incoming = root / ".incoming"
    incoming.mkdir(exist_ok=True)
    _cleanup(incoming, on_notice=on_notice)
    staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        for relative, data in built.files.items():
            path = staging / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_new(path, data)
        for directory in sorted({p.parent for p in staging.rglob("*") if p.is_file()}):
            _fsync_dir(directory)
        _write_new(staging / CATCHMENTS_FILE, content)
        _write_new(staging / _SIDECAR, _canonical(meta))
        _fsync_dir(staging)
        target = _validate_slot(root, f"{collection.slot.directory}/{label}_{sha[:8]}")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            _publish_dir(staging, target, _SIDECAR)
        except FileExistsError as exc:
            if (target / _SIDECAR).is_file():
                return target / CATCHMENTS_FILE, False
            raise ObserwatorStoreConflictError(
                message("catchments.version_collision", path=target)
            ) from exc
        return target / CATCHMENTS_FILE, True
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _cancelled_report(provider: str) -> CatchmentsReport:
    return CatchmentsReport("cancelled", None, None, 0, 0, (), 0, provider=provider)


def build_catchments(
    root: RootArg | None = None,
    /,
    *,
    provider: str = "IMGW",
    kartograf_root: PathArg | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> CatchmentsReport:
    """
    Build the catchments of a provider's gauges from a Kartograf store.

    Reads the current catchments of a CAMELS release in the Kartograf store: CAMELS-PL's
    with its gauging stations for IMGW-PIB (``kartograf hydro download --product camels
    --country pl --whole-country``; Kartograf ADR-062), CAMELS-CZ's for ČHMÚ
    (``--country cz``; Kartograf ADR-076). They are checked against their sidecars and
    published as one version of ``catchments:pl.imgw.catchments`` or
    ``catchments:cz.chmu.catchments`` in the data root (see the module): per gauge the
    catchment at full resolution in WGS 84, simplified
    for the map, its area, the gauges upstream and the release; the invalid
    geometries repaired, each with the warning ``catchment_repaired``. A build whose
    Kartograf files and method equal those of the current version computes nothing
    and is ``unchanged``. Kartograf's store is only read.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root to write; None is the default data root (DEV-19.2). Its first
        write creates its marker (DEV-19.13).
    provider : {"IMGW", "CHMU"}, optional
        The provider whose gauges the catchments are of.
    kartograf_root : str, os.PathLike or None, optional
        The Kartograf store; None is Kartograf's default store (``KARTOGRAF_ROOT``,
        ``[kartograf] root`` of ``nogat.toml``, else ``<data_dir>/kartograf``).
    on_progress : ProgressHook or None, optional
        Called after each of the five steps (``unit="step"``).
    on_notice : NoticeHook or None, optional
        Gets the warnings ``catchment_repaired``, ``gauge_without_catchment`` and
        ``gauge_left_out`` (a gauge of CAMELS-CZ whose station is another gauge's) and
        the ``license_terms`` notice of a new version.
    cancel : Cancel or None, optional
        Polled between the steps and every 256 gauges; True ends the build with the
        ``cancelled`` report and nothing published.

    Returns
    -------
    CatchmentsReport
        ``new`` or ``unchanged`` with the version, the release and the counts.

    Raises
    ------
    ObserwatorError
        Code ``missing_dependency`` (``details.reason`` ``catchments_extra``) without
        the extra ``catchments``.
    ObserwatorValidationError
        If ``provider`` has no collection.
    ObserwatorStoreError
        Code ``not_found`` (``details.reason`` ``no_camels_files``) when the Kartograf
        store or the files of the collection are missing; ``store_unavailable`` for a
        directory without Kartograf's marker or a data root that is none
        (``wrong_root`` for a raw root).
    ObserwatorDataError
        If a Kartograf file differs from its sidecar or from the collection's layout
        (fields, CRS, codes, geometry types), or a geometry cannot be repaired.
    """
    collection = _collection(provider)
    lib = _libraries()
    target = root if root is not None else store_root(kind="data").root
    refuse_root(target, kind="data")
    opened = lenient_store(target, kind="data")
    source = _source(lib, collection, kartograf_root)
    current = _current(opened.root, collection.slot)
    if current is not None and _unchanged(current, source):
        if on_progress is not None:
            on_progress(
                Progress(
                    _STEPS,
                    _STEPS,
                    "step",
                    "unchanged",
                    message("catchments.unchanged", version=current.directory.name),
                )
            )
        return _report("unchanged", current)
    built = _compute(lib, source, on_progress, on_notice, cancel)
    if built is None or (cancel is not None and cancel()):
        return _cancelled_report(provider)
    handle = prepare_store(target, kind="data")
    path, created = _publish(handle.root, built, source, on_notice)
    status: Literal["new", "unchanged"] = "new" if created else "unchanged"
    if on_progress is not None:
        on_progress(
            Progress(
                _STEPS,
                _STEPS,
                "step",
                status,
                message("catchments.published", version=path.parent.name),
            )
        )
    if created and on_notice is not None:
        on_notice(_license_notice(collection.slot, source.lines))
    return _report(status, _load(path.parent, read_meta(path)))


def check_catchments(
    root: RootArg | None = None,
    /,
    *,
    provider: str = "IMGW",
    kartograf_root: PathArg | None = None,
    on_notice: NoticeHook | None = None,
) -> StorePlan:
    """
    Plan `build_catchments` without writing: compare Kartograf's files with the version.

    Only the sidecars of Kartograf's files and the current version are read: no
    geometry, so the plan needs Kartograf but not the time of a build.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default data root.
    provider : {"IMGW", "CHMU"}, optional
        The provider whose gauges the catchments are of.
    kartograf_root : str, os.PathLike or None, optional
        The Kartograf store; None is Kartograf's default store.
    on_notice : NoticeHook or None, optional
        Unused; accepted as every plan accepts it.

    Returns
    -------
    StorePlan
        One action ``catchments build``: ``current`` (the current version was built
        from these files by this method), ``newer`` (they differ: a build writes a new
        version) or ``missing`` (no version yet); ``check_failed`` with the reason
        when the Kartograf store or the extra is missing, or ``conflict`` for a root a
        write turns away.
    """
    collection = _collection(provider)
    source_name = collection.slot.collection
    target = root if root is not None else store_root(kind="data").root
    refused = root_conflict_plan("catchments build", target, kind="data")
    if refused is not None:
        return refused
    opened = lenient_store(target, kind="data")
    try:
        lib = _libraries()
        source = _source(lib, collection, kartograf_root)
        current = _current(opened.root, collection.slot)
    except ObserwatorError as exc:
        action = PlanAction("catchments build", "check_failed", reason(exc))
    else:
        release = str(source.release.get("version"))
        if current is None:
            action = PlanAction(
                "catchments build",
                "missing",
                message("catchments.plan_missing", source=source_name, release=release),
            )
        elif _unchanged(current, source):
            action = PlanAction(
                "catchments build",
                "current",
                message(
                    "catchments.plan_current",
                    source=source_name,
                    release=release,
                    version=current.directory.name,
                ),
            )
        else:
            action = PlanAction(
                "catchments build",
                "newer",
                message(
                    "catchments.plan_newer",
                    source=source_name,
                    release=release,
                    version=current.directory.name,
                ),
            )
    return StorePlan(
        "obserwator-plan/1", opened.root, datetime.now(UTC), (), {}, (action,)
    )


# --------------------------------------------------------------------------
# Reading: summaries and exports
# --------------------------------------------------------------------------


def _check_codes(codes: Sequence[str], provider: str, option: str) -> None:
    """Refuse a code that is none of the provider's gauges."""
    for code in codes:
        if provider_of_code(code) != provider:
            raise ObserwatorValidationError(
                message(
                    "catchments.station_code",
                    station=code,
                    provider=get_provider(provider).short_name,
                ),
                details={"option": option, "value": code},
            )


def choose_index(
    version: PathArg | None,
    /,
    *,
    root: RootArg | None,
    provider: str | None = None,
    codes: Sequence[str] = (),
    option: str = "stations",
) -> CatchmentsIndex:
    """
    The version a reader asks for: the one given, else a provider's current one.

    Parameters
    ----------
    version : str, os.PathLike or None
        A catchments version, or None.
    root : str, os.PathLike, StoreHandle or None
        The data root.
    provider : str or None, optional
        The provider of the gauges; None is that of the first of ``codes``, else IMGW-PIB.
    codes : sequence of str, optional
        The gauges asked for: each must be of the version's provider.
    option : str, optional
        The option that named them, for an error.

    Returns
    -------
    CatchmentsIndex

    Raises
    ------
    ObserwatorValidationError
        For a provider without catchments, or a code of another one.
    ObserwatorStoreError, ObserwatorDataError
        As `read_catchments_index`.
    """
    if provider is not None:
        _collection(provider)
    if version is None:
        named = provider or (provider_of_code(codes[0]) if codes else None) or "IMGW"
        owner = named if named in _COLLECTIONS else "IMGW"
        _check_codes(codes, owner, option)
        return read_catchments_index(root=root, provider=owner)
    index = read_catchments_index(version, root=root)
    if provider is not None and index.slot.provider != provider:
        raise ObserwatorValidationError(
            message(
                "catchments.other_provider",
                version=index.directory.name,
                provider=get_provider(index.slot.provider).short_name,
            ),
            details={"option": "provider", "value": provider},
        )
    _check_codes(codes, index.slot.provider, option)
    return index


def _features(index: CatchmentsIndex, root: Path | None) -> dict[str, StationFeature]:
    """
    Each gauge as a station the instance filter judges: its provider's catalog entry.

    A gauge missing from the current catalog (or a version without one) is located by the
    collection's point, which CAMELS-CZ does not give.
    """
    provider = index.slot.provider
    catalog: dict[str, StationFeature] = {}
    if root is not None:
        with contextlib.suppress(ObserwatorStoreError):
            catalog = {
                feature.station_code: feature
                for feature in read_catalog(root=root, provider=provider)
            }
    found: dict[str, StationFeature] = {}
    for code, entry in index.entries.items():
        feature = catalog.get(code)
        if feature is None:
            point = entry.get("point")
            feature = StationFeature(
                code,
                (float(point[0]), float(point[1])) if point else None,
                {},
                provider,
            )
        elif feature.provider != provider:
            feature = StationFeature(
                code, feature.geometry, feature.properties, provider
            )
        found[code] = feature
    return found


def _kept(
    index: CatchmentsIndex,
    keep: Callable[[StationFeature], bool] | None,
) -> frozenset[str]:
    """The gauges an instance serves (`keep`); every gauge without one."""
    if keep is None:
        return frozenset(index.entries)
    features = _features(index, _store_of(index.directory))
    return frozenset(code for code, feature in features.items() if keep(feature))


def _store_of(directory: Path) -> Path | None:
    """The data root of a version directory; None for a version outside a store."""
    below = directory.parts[-4:-2]
    return directory.parents[3] if below == ("catchments", "versions") else None


def _summary(
    index: CatchmentsIndex, code: str, served: frozenset[str]
) -> CatchmentSummary:
    entry = index.entry(code)
    return CatchmentSummary(
        code,
        entry.get("name"),
        entry.get("water_body"),
        float(entry["area_km2"]),
        tuple(item for item in entry.get("upstream", ()) if item in served),
        entry.get("repaired"),
        str(index.release["version"]),
        index.path,
    )


def list_catchments(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    provider: str | None = None,
    stations: Iterable[str] | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> tuple[CatchmentSummary, ...]:
    """
    List the catchments of a version: each gauge's area, upstream gauges and release.

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        A catchments version: its directory, ``catchments.json`` or sidecar,
        absolute or relative to ``root``. None reads the current version of ``root``.
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default data root.
    provider : {"IMGW", "CHMU"} or None, optional
        The provider of the gauges; None is that of ``stations``, else IMGW-PIB.
    stations : iterable of str or None, optional
        Only these gauges (codes of one provider), in this order; a gauge without a
        catchment is ``not_found``. None lists every gauge by its code.
    keep : callable or None, optional
        Lists only the gauges for which it returns True (a server's instance,
        ADR-025), and names only those among the upstream gauges; given each gauge
        as its station of its provider's current catalog (else at the collection's
        point).
        No option of the command catalog: the CLI and MCP list every gauge.

    Returns
    -------
    tuple of CatchmentSummary
        The summaries, without geometries.

    Raises
    ------
    ObserwatorValidationError
        If a code of ``stations`` is none of the provider's.
    ObserwatorStoreError
        Code ``not_found``: no catchments version, or a gauge of ``stations`` without
        a catchment (``details.reason`` ``no_catchment``) or not served (``keep``).
    ObserwatorDataError
        If the version differs from its sidecar.
    """
    chosen = (
        None
        if stations is None
        else tuple(dict.fromkeys(str(code) for code in stations))
    )
    index = choose_index(version, root=root, provider=provider, codes=chosen or ())
    served = _kept(index, keep)
    if chosen is None:
        codes = sorted(served)
    else:
        codes = [_served(index, code, served, "stations") for code in chosen]
    return tuple(_summary(index, code, served) for code in codes)


def _served(
    index: CatchmentsIndex, code: str, served: frozenset[str], option: str
) -> str:
    """The code of a gauge with a catchment that ``keep`` serves; else ``not_found``."""
    index.entry(code)
    if code not in served:
        raise ObserwatorStoreError(
            message("instance.station_not_served", station=code),
            code="not_found",
            details={"option": option, "value": code, "reason": "not_served"},
        )
    return code


def _relative_version(index: CatchmentsIndex) -> str:
    """The version directory relative to its data root, with ``/``, else its name."""
    root = _store_of(index.directory)
    if root is None:
        return index.directory.name
    return index.directory.relative_to(root).as_posix()


def _properties(
    index: CatchmentsIndex, code: str, served: frozenset[str]
) -> dict[str, Any]:
    entry = index.entry(code)
    return {
        "station_code": code,
        "name": entry.get("name"),
        "water_body": entry.get("water_body"),
        "area_km2": entry["area_km2"],
        "upstream": [item for item in entry.get("upstream", ()) if item in served],
        "repaired": entry.get("repaired"),
        "release": index.release["version"],
    }


def _feature_text(index: CatchmentsIndex, code: str, served: frozenset[str]) -> str:
    """One GeoJSON Feature: the properties, then the stored geometry spliced in."""
    head = json.dumps(
        {"type": "Feature", "id": code, "properties": _properties(index, code, served)},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return f'{head[:-1]},"geometry":{index.geometry(code)}}}'


def _head(index: CatchmentsIndex) -> dict[str, Any]:
    """The foreign members of the export: version, release, source, licence, lines."""
    return {
        "type": "FeatureCollection",
        "schema": EXPORT_SCHEMA,
        "catchments_version": _relative_version(index),
        "release": dict(index.release),
        "releases": list(index.document.get("releases", ())),
        "source": index.document.get("source"),
        "license": index.document.get("license"),
        "area_method": AREA_METHOD,
        **index.lines.fields(),
    }


def _geojson_lines(
    index: CatchmentsIndex,
    codes: Sequence[str],
    served: frozenset[str],
    cancel: Cancel | None,
) -> Iterator[str]:
    head = json.dumps(_head(index), ensure_ascii=False, separators=(",", ":"))
    yield head[:-1] + ',"features":[\n'
    last = len(codes) - 1
    for number, code in enumerate(codes):
        if number % _CANCEL_EVERY == 0:
            _check_cancel(cancel)
        yield _feature_text(index, code, served) + ("," if number < last else "") + "\n"
    yield "]}\n"


def _wkb_polygon(rings: Sequence[Sequence[Sequence[float]]]) -> bytes:
    parts = [struct.pack("<BII", 1, 3, len(rings))]
    for ring in rings:
        parts.append(struct.pack("<I", len(ring)))
        parts.append(struct.pack(f"<{2 * len(ring)}d", *(c for p in ring for c in p)))
    return b"".join(parts)


def _gpkg_geometry(geometry: Mapping[str, Any]) -> tuple[bytes, list[float]]:
    """
    A GeoJSON polygon as GeoPackage's binary of a MultiPolygon, with its envelope.

    The header ``GP``, version 0, little-endian with the envelope [minx, maxx, miny,
    maxy], SRS 4326, then ISO WKB (GeoPackage 1.4, 2.1.3).
    """
    polygons = (
        [geometry["coordinates"]]
        if geometry["type"] == "Polygon"
        else geometry["coordinates"]
    )
    xs = [p[0] for polygon in polygons for ring in polygon for p in ring]
    ys = [p[1] for polygon in polygons for ring in polygon for p in ring]
    envelope = [min(xs), max(xs), min(ys), max(ys)]
    body = struct.pack("<BII", 1, 6, len(polygons)) + b"".join(
        _wkb_polygon(polygon) for polygon in polygons
    )
    header = b"GP" + struct.pack("<BBi4d", 0, 0b00000011, 4326, *envelope)
    return header + body, envelope


def _write_gpkg(
    path: Path,
    index: CatchmentsIndex,
    codes: Sequence[str],
    served: frozenset[str],
    cancel: Cancel | None,
) -> None:
    """
    A GeoPackage of catchments: one layer ``catchments`` of MultiPolygons in WGS 84.

    Each feature has the code, name, water body, area, upstream gauges (joined by
    ``;``), the reason of a repair, the release and DOI and the lines of the
    catchments (``attribution``, ``terms_notice``, one per line), which the layer's
    description repeats (Nogat DEV-20.5). The metadata of the file has the id of the
    export's schema and how the areas are measured (Nogat DAT-6.4, DAT-5.3), in GDAL's
    form, so ``ogrinfo`` prints both.
    """
    lines = index.lines
    stamp = index.meta.downloaded_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            f"""
            PRAGMA application_id = 1196444487;
            PRAGMA user_version = 10400;
            CREATE TABLE gpkg_spatial_ref_sys (
                srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY,
                organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL,
                definition TEXT NOT NULL, description TEXT);
            CREATE TABLE gpkg_contents (
                table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL,
                identifier TEXT UNIQUE, description TEXT DEFAULT '',
                last_change DATETIME NOT NULL, min_x DOUBLE, min_y DOUBLE,
                max_x DOUBLE, max_y DOUBLE, srs_id INTEGER,
                CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id)
                    REFERENCES gpkg_spatial_ref_sys(srs_id));
            CREATE TABLE gpkg_geometry_columns (
                table_name TEXT NOT NULL, column_name TEXT NOT NULL,
                geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL,
                z TINYINT NOT NULL, m TINYINT NOT NULL,
                CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name),
                CONSTRAINT fk_gc_tn FOREIGN KEY (table_name)
                    REFERENCES gpkg_contents(table_name),
                CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id)
                    REFERENCES gpkg_spatial_ref_sys (srs_id));
            CREATE TABLE gpkg_extensions (
                table_name TEXT, column_name TEXT, extension_name TEXT NOT NULL,
                definition TEXT NOT NULL, scope TEXT NOT NULL,
                CONSTRAINT ge_tce UNIQUE (table_name, column_name, extension_name));
            CREATE TABLE gpkg_metadata (
                id INTEGER CONSTRAINT m_pk PRIMARY KEY ASC NOT NULL,
                md_scope TEXT NOT NULL DEFAULT 'dataset',
                md_standard_uri TEXT NOT NULL,
                mime_type TEXT NOT NULL DEFAULT 'text/xml',
                metadata TEXT NOT NULL DEFAULT '');
            CREATE TABLE gpkg_metadata_reference (
                reference_scope TEXT NOT NULL, table_name TEXT, column_name TEXT,
                row_id_value INTEGER, timestamp DATETIME NOT NULL
                    DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                md_file_id INTEGER NOT NULL, md_parent_id INTEGER,
                CONSTRAINT crmr_mfi_fk FOREIGN KEY (md_file_id)
                    REFERENCES gpkg_metadata(id),
                CONSTRAINT crmr_mpi_fk FOREIGN KEY (md_parent_id)
                    REFERENCES gpkg_metadata(id));
            CREATE TABLE "{_GPKG_LAYER}" (
                fid INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
                geom MULTIPOLYGON, station_code TEXT NOT NULL, name TEXT,
                water_body TEXT, area_km2 REAL NOT NULL, upstream TEXT,
                repaired TEXT, release TEXT NOT NULL, doi TEXT,
                attribution TEXT NOT NULL, terms_notice TEXT);
            """
        )
        connection.executemany(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("Undefined cartesian SRS", -1, "NONE", -1, "undefined", None),
                ("Undefined geographic SRS", 0, "NONE", 0, "undefined", None),
                ("WGS 84 geodetic", 4326, "EPSG", 4326, _WGS84_WKT, None),
            ],
        )
        bounds = [math.inf, math.inf, -math.inf, -math.inf]
        for number, code in enumerate(codes):
            if number % _CANCEL_EVERY == 0:
                _check_cancel(cancel)
            properties = _properties(index, code, served)
            blob, envelope = _gpkg_geometry(json.loads(index.geometry(code)))
            bounds = [
                min(bounds[0], envelope[0]),
                min(bounds[1], envelope[2]),
                max(bounds[2], envelope[1]),
                max(bounds[3], envelope[3]),
            ]
            connection.execute(
                f'INSERT INTO "{_GPKG_LAYER}" (geom, station_code, name, water_body, '
                "area_km2, upstream, repaired, release, doi, attribution, "
                "terms_notice) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    blob,
                    code,
                    properties["name"],
                    properties["water_body"],
                    properties["area_km2"],
                    ";".join(properties["upstream"]),
                    properties["repaired"],
                    properties["release"],
                    index.release.get("doi"),
                    "\n".join(lines.attribution),
                    "\n".join(lines.terms_notice) or None,
                ),
            )
        connection.execute(
            "INSERT INTO gpkg_contents VALUES (?, 'features', ?, ?, ?, ?, ?, ?, ?, 4326)",
            (
                _GPKG_LAYER,
                _GPKG_LAYER,
                "\n".join(lines.lines),
                stamp,
                *(bounds if codes else (None, None, None, None)),
            ),
        )
        connection.executemany(
            "INSERT INTO gpkg_extensions VALUES (?, NULL, 'gpkg_metadata', "
            "'http://www.geopackage.org/spec140/#extension_metadata', 'read-write')",
            [("gpkg_metadata",), ("gpkg_metadata_reference",)],
        )
        connection.execute(
            "INSERT INTO gpkg_metadata VALUES "
            "(1, 'dataset', 'http://gdal.org', 'text/xml', ?)",
            (_GPKG_METADATA,),
        )
        connection.execute(
            "INSERT INTO gpkg_metadata_reference VALUES "
            "('geopackage', NULL, NULL, NULL, ?, 1, NULL)",
            (stamp,),
        )
        connection.execute(
            "INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', 'MULTIPOLYGON', "
            "4326, 0, 0)",
            (_GPKG_LAYER,),
        )
        connection.commit()
    finally:
        connection.close()


@overload
def export_catchments(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    provider: str | None = None,
    station: str | None = None,
    format: Literal["geojson", "gpkg"] = "geojson",
    output: None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> Iterator[str]: ...


@overload
def export_catchments(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    provider: str | None = None,
    station: str | None = None,
    format: Literal["geojson", "gpkg"] = "geojson",
    output: PathArg,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> OutputReport: ...


def export_catchments(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    provider: str | None = None,
    station: str | None = None,
    format: Literal["geojson", "gpkg"] = "geojson",
    output: PathArg | None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> OutputReport | Iterator[str]:
    """
    Export one gauge's catchment or every catchment as GeoJSON or a GeoPackage.

    GeoJSON (UTF-8, LF lines) is one ``obserwator-catchments-export/1`` document: an
    RFC 7946 FeatureCollection in WGS 84 whose foreign members name the version
    (``catchments_version``, relative to the root), the ``release`` read and every
    release with its bytes (``releases``), Kartograf's files (``source``), the
    ``license`` and the lines ``attribution`` and ``terms_notice``
    (`CatchmentsIndex.lines`; ADR-012, DEV-20.12). Each feature, one line, has the gauge's
    code as ``id``, the catchment at full resolution and the properties
    ``station_code``, ``name``, ``water_body``, ``area_km2``, ``upstream``,
    ``repaired`` and
    ``release``. A GeoPackage (binary, so it needs ``output``) holds the same
    features as MultiPolygons in the layer ``catchments``, with the lines in each
    feature and in the layer's description. A GUI and REST name the file
    ``obserwator_catchment_<code>.<format>`` (all: ``obserwator_catchments``).

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        A catchments version (its directory, ``catchments.json`` or sidecar); None
        exports the current version of ``root``.
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default data root.
    provider : {"IMGW", "CHMU"} or None, optional
        The provider of the gauges; None is that of ``station``, else IMGW-PIB.
    station : str or None, optional
        One gauge's catchment; None exports every catchment by code.
    format : {"geojson", "gpkg"}, optional
        The format.
    output : str, os.PathLike or None, optional
        The one plain file to write (DEV-19.1), atomically; None returns the GeoJSON
        lines, byte-identical to the file.
    force : bool, optional
        Replace an existing ``output``; needs ``output``.
    on_progress : ProgressHook or None, optional
        Called once after the export (``unit="row"``).
    on_notice : NoticeHook or None, optional
        Called with the ``license_terms`` notice before the first line.
    cancel : Cancel or None, optional
        Polled before the first line, every 256 catchments and before the file
        replaces the target; True aborts the export.
    keep : callable or None, optional
        Exports only the gauges it returns True for (a server's instance, ADR-025),
        and names only those among the upstream gauges; see `list_catchments`.

    Returns
    -------
    OutputReport or Iterator[str]
        With ``output`` the written file; otherwise the lazy GeoJSON lines.

    Raises
    ------
    ObserwatorValidationError
        If ``format`` is unknown, ``station`` is none of the provider's, a GeoPackage has
        no ``output``, ``output`` is a directory or ``force`` comes without it.
    ObserwatorError
        Code ``conflict``: ``output`` exists without ``force`` or lies in a store.
    ObserwatorStoreError
        Code ``not_found``: no catchments version, or the gauge has no catchment
        (``details.reason`` ``no_catchment``) or is not served (``keep``).
    ObserwatorCancelledError
        If ``cancel`` returns True; the target stays untouched.
    ObserwatorDataError
        If the version or a geometry file differs from its SHA-256.
    """
    _format(format, FORMATS)
    _needs_output(format, output)
    target = _target(output, force=force)
    index = choose_index(
        version,
        root=root,
        provider=provider,
        codes=() if station is None else (str(station),),
        option="station",
    )
    served = _kept(index, keep)
    if station is not None:
        codes = [_served(index, str(station), served, "station")]
    else:
        codes = [code for code in sorted(index.entries) if code in served]
    _check_cancel(cancel)
    if on_notice is not None:
        on_notice(_license_notice(index.slot, index.lines))
    done = message("catchments.exported", count=len(codes))

    def finish(text: str) -> None:
        if on_progress is not None:
            on_progress(Progress(len(codes), len(codes), "row", "written", text))

    if format == "gpkg":
        assert target is not None
        with tempfile.TemporaryDirectory(prefix="obserwator-catchments-") as scratch:
            scratch_path = Path(scratch) / "obserwator-catchments.gpkg"
            _write_gpkg(scratch_path, index, codes, served, cancel)

            def chunks() -> Iterator[bytes]:
                with scratch_path.open("rb") as stream:
                    yield from iter(lambda: stream.read(1024 * 1024), b"")

            report = _write(chunks(), target, cancel)
        finish(message("export.exported_to_file", done=done, target=target))
        return report
    lines = _geojson_lines(index, codes, served, cancel)
    if target is None:

        def streamed() -> Iterator[str]:
            yield from lines
            finish(done)

        return streamed()
    report = _write((text.encode("utf-8") for text in lines), target, cancel)
    finish(message("export.exported_to_file", done=done, target=target))
    return report
