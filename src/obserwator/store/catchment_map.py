"""
The catchment of a gauge as a map draws it (ADR-037), for the GUI and ``catchments read``.

The current catchments version of the gauge's provider (`build_catchments`) is read once per
version, catalog of that provider and instance: its index and the summary of each gauge the
instance serves (`list_catchments` with the instance's ``keep``, ADR-025: the catchments
follow the provider's filter and the area clip), whose gauges upstream are named only when
served too. A gauge's answer holds its summary, the gauges upstream (the largest catchment first), the
outlines the map draws (the gauge's catchment and, faint, those upstream; none
downstream). The outlines come from the levels the version stores for the map
(`MAP_TOLERANCES`: 20 m and 200 m), chosen by `MAP_VERTICES`: the finest level within it
for the gauge's catchment, then the finest within what is left for every catchment
upstream together, else the coarsest (Tczew, 506 gauges upstream: about 136,000 vertices
at 200 m). The outlines of one level share their boundaries where the catchments are
nested (ADR-037 erratum of 2026-11-30); a gauge's at 20 m and those upstream of it at
200 m do not.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from obserwator.exceptions import ObserwatorError
from obserwator.instance import provider_of_code
from obserwator.messages import message
from obserwator.store.analyses import _data_root
from obserwator.store.cards import known_station
from obserwator.store.catalog import RootArg
from obserwator.store.catchments import (
    MAP_TOLERANCES,
    CatchmentsIndex,
    CatchmentSummary,
    list_catchments,
    read_catchments_index,
)
from obserwator.store.reader import CATCHMENTS, current_version, read_catalog
from obserwator.store.snapshot import CATALOG_SLOTS, Snapshot, _version
from obserwator.store.types import StationFeature

__all__ = ["read_catchment"]

SCHEMA = "obserwator-catchment/1"
MAP_VERTICES = 100_000
"""The vertices the map draws of a gauge's catchment and those upstream at most, where a
stored level allows it (`map_levels`)."""


@dataclass(frozen=True)
class ServedCatchments:
    """
    A catchments version as an instance serves it.

    Attributes
    ----------
    index : CatchmentsIndex
        The version, checked against its sidecar.
    summaries : Mapping of str to CatchmentSummary
        Each gauge served by its code, its gauges upstream reduced to those served.
    keep : callable or None
        The instance's ``keep`` (`Instance.keeps`); None serves every gauge.
    root : Path
        The data root holding the version.
    """

    index: CatchmentsIndex
    summaries: Mapping[str, CatchmentSummary]
    keep: Callable[[StationFeature], bool] | None
    root: Path

    @property
    def release(self) -> str:
        """The release of the version's collection (``2.1.0``)."""
        return str(self.index.release["version"])

    def summary(self, code: str) -> CatchmentSummary:
        """
        A served gauge's summary; ``not_found`` for any other.

        Raises
        ------
        ObserwatorError
            ``not_found`` with ``details.reason`` ``no_catchment``.
        """
        found = self.summaries.get(code)
        if found is None:
            raise ObserwatorError(
                message(
                    "gui.errors.no_catchment",
                    station=code,
                    source=self.index.slot.collection,
                    release=self.release,
                ),
                code="not_found",
                details={"option": "station", "value": code, "reason": "no_catchment"},
            )
        return found


def read_served(
    version: Path, root: Path, keep: Callable[[StationFeature], bool] | None
) -> ServedCatchments:
    """
    Read a catchments version and the summaries of the gauges ``keep`` serves.

    Parameters
    ----------
    version : Path
        The version's ``catchments.json``.
    root : Path
        The data root.
    keep : callable or None
        The instance's ``keep``; None serves every gauge.

    Returns
    -------
    ServedCatchments
    """
    index = read_catchments_index(version.parent, root=root)
    summaries = list_catchments(index.directory, root=root, keep=keep)
    return ServedCatchments(
        index, {item.station_code: item for item in summaries}, keep, root
    )


def _vertices(index: CatchmentsIndex, code: str, tolerance: int) -> int:
    level = index.entry(code)["map"][MAP_TOLERANCES.index(tolerance)]
    return int(level["vertices"])


def map_levels(
    index: CatchmentsIndex, code: str, upstream: Sequence[str]
) -> tuple[int, int]:
    """
    The stored levels [m] of a gauge's outline and of those upstream (`MAP_VERTICES`).

    Parameters
    ----------
    index : CatchmentsIndex
        The version.
    code : str
        The gauge.
    upstream : sequence of str
        The gauges upstream drawn with it.

    Returns
    -------
    tuple of int
        The tolerance of the gauge's outline, then of every outline upstream: the finest
        level within the budget (for those upstream, what the gauge's outline leaves of
        it), else the coarsest.
    """
    levels = sorted(MAP_TOLERANCES)

    def finest(count: Callable[[int], int], budget: int) -> int:
        return next((level for level in levels if count(level) <= budget), levels[-1])

    own = finest(lambda level: _vertices(index, code, level), MAP_VERTICES)
    left = MAP_VERTICES - _vertices(index, code, own)
    above = finest(
        lambda level: sum(_vertices(index, item, level) for item in upstream), left
    )
    return own, above


def _feature(index: CatchmentsIndex, code: str, tolerance: int) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": code,
        "properties": {"code": code},
        "geometry": json.loads(index.geometry(code, tolerance)),
    }


def catchment_document(
    served: ServedCatchments,
    code: str,
    stations: Mapping[str, StationFeature],
    version: Mapping[str, Any],
) -> dict[str, Any]:
    """
    A station's catchment and those upstream of it as a map draws them.

    Parameters
    ----------
    served : ServedCatchments
        The version as the instance serves it.
    code : str
        The gauge.
    stations : Mapping of str to StationFeature
        The stations of the current catalogs (``code`` among them): a gauge upstream
        among them is a link.
    version : Mapping
        The version as the session names it (label, SHA-256, date).

    Returns
    -------
    dict
        ``station``, ``held`` (whether the version holds a catchment of it that the
        instance serves), the ``source_name`` and the ``release`` of the collection read
        and the ``version``; of a catchment held also the collection's ``name`` and
        ``water_body`` (null in CAMELS-CZ, which gives none), ``area_km2``,
        ``area_method`` (``ellipsoidal``), ``repaired`` (GEOS's reason or null), the
        gauges ``upstream`` (``code``, ``name`` and ``river`` of the catalog, else the
        collection's, ``area_km2``, ``station``: whether the catalogs hold it), the
        ``map`` (``tolerance_m`` of the gauge's outline and
        ``upstream_tolerance_m``, ``vertices``, the Feature ``catchment`` and the
        FeatureCollection ``upstream``), the ``license`` and the version's lines
        (`CatchmentsIndex.lines`). A station without one is no error: the page asks of
        every gauge it may have one of, and says the collection holds none.
    """
    index = served.index
    head = {
        "schema": SCHEMA,
        "station_code": code,
        "station": code,
        "source_name": index.slot.collection,
        "release": dict(index.release),
        "version": dict(version),
    }
    summary = served.summaries.get(code)
    if summary is None:
        return {**head, "held": False}
    upstream = sorted(
        summary.upstream,
        key=lambda item: (-served.summaries[item].area_km2, item),
    )
    own, above = map_levels(index, code, upstream)

    def gauge(item: str) -> dict[str, Any]:
        found = served.summaries[item]
        feature = stations.get(item)
        props = feature.properties if feature is not None else {}
        return {
            "code": item,
            "name": props.get("name") or found.name,
            "river": props.get("river") or found.water_body,
            "area_km2": found.area_km2,
            "station": feature is not None,
        }

    return {
        **head,
        "held": True,
        "name": summary.name,
        "water_body": summary.water_body,
        "area_km2": summary.area_km2,
        "area_method": summary.area_method,
        "repaired": summary.repaired,
        "upstream": [gauge(item) for item in upstream],
        "map": {
            "tolerance_m": own,
            "upstream_tolerance_m": above,
            "vertices": _vertices(index, code, own)
            + sum(_vertices(index, item, above) for item in upstream),
            "catchment": _feature(index, code, own),
            "upstream": {
                "type": "FeatureCollection",
                "features": [_feature(index, item, above) for item in upstream],
            },
        },
        "license": index.document.get("license"),
        **index.lines.fields(),
    }


def no_catchments() -> ObserwatorError:
    """``not_found`` of a data root without catchments of the station's provider."""
    return ObserwatorError(
        message("gui.errors.no_catchments"),
        code="not_found",
        details={"option": "root", "reason": "no_catchments"},
    )


def read_catchment(root: RootArg | None = None, /, *, station: str) -> dict[str, Any]:
    """
    Read the catchment of a gauge and those upstream of it, simplified for a map.

    CAMELS-PL's or CAMELS-CZ's catchments in the data root (`build_catchments`,
    ADR-037), their outlines at the finest stored level a page draws at once (`map_levels`);
    `export_catchments` gives the outlines of 2 m.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; the default one without it.
    station : str
        Station code.

    Returns
    -------
    dict
        ``obserwator-catchment/1`` (`catchment_document`); ``held`` is False for a
        station the collection has no catchment of.

    Raises
    ------
    ObserwatorError
        ``not_found`` for a station the current catalogs do not hold, or a data root
        without catchments of its provider's gauges (``details.reason``
        ``no_catchments``).
    ObserwatorDataError
        If the catchments differ from their sidecar.
    ObserwatorStoreError
        Code ``store_unavailable`` when the root is no data root.
    """
    path = _data_root(root)
    provider = provider_of_code(station)
    slot = None if provider is None else CATALOG_SLOTS.get(provider)
    held = slot is not None and current_version(path, slot=slot) is not None
    features = {
        feature.station_code: feature
        for feature in (read_catalog(root=path, provider=provider) if held else ())
    }
    known_station(Snapshot(features=features), station)
    catchments = CATCHMENTS.get(provider or "")
    version = None if catchments is None else _version(catchments.slot, path)
    if version is None:
        raise no_catchments()
    served = read_served(version.path, path, None)
    return catchment_document(served, station, features, version.to_dict())
