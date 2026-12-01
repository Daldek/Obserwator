"""
The CAMELS-PL catchment of a gauge as the GUI shows it (ADR-037).

The data root's current catchments version (`build_catchments`) is read once per version,
IMGW-PIB catalog and instance: its index and the summary of each gauge the instance serves
(`list_catchments` with the instance's ``keep``, ADR-025: the catchments follow IMGW-PIB's
filter and the area clip), whose gauges upstream are named only when served too. A
gauge's answer holds its summary, the gauges upstream (the largest catchment first), the
outlines the map draws (the gauge's catchment and, faint, those upstream; none downstream)
and its files. The outlines come from the levels the version stores for the map
(`MAP_TOLERANCES`: 20 m and 200 m), chosen by `MAP_VERTICES`: the finest level within it
for the gauge's catchment, then the finest within what is left for every catchment
upstream together, else the coarsest (Tczew, 506 gauges upstream: about 136,000 vertices
at 200 m). The outlines of one level share their boundaries where the catchments are
nested (ADR-037 erratum of 2026-11-30); a gauge's at 20 m and those upstream of it at
200 m do not.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from obserwator._file_names import catchment_file_name
from obserwator.gui._http import GuiError
from obserwator.messages import message
from obserwator.store import CatchmentSummary, export_catchments, list_catchments
from obserwator.store.catchments import (
    FORMATS,
    LICENSE_URL,
    MAP_TOLERANCES,
    CatchmentsIndex,
    read_catchments_index,
)
from obserwator.store.types import StationFeature

MAP_VERTICES = 100_000
"""The vertices the map draws of a gauge's catchment and those upstream at most, where a
stored level allows it (`map_levels`)."""

CatchmentFormat = Literal["geojson", "gpkg"]
"""The formats of a gauge's catchment file (`export_catchments`)."""
PROCESSED = str(message("legal.camels_processed_attribution"))
"""LP, the line of the processing every catchments product carries (DEV-20.12)."""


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
        """The CAMELS-PL release of the version (``2.1.0``)."""
        return str(self.index.release["version"])

    def summary(self, code: str) -> CatchmentSummary:
        """
        A served gauge's summary; ``not_found`` for any other.

        Raises
        ------
        GuiError
            ``not_found`` with ``details.reason`` ``no_catchment``.
        """
        found = self.summaries.get(code)
        if found is None:
            raise GuiError(
                "not_found",
                message("gui.errors.no_catchment", station=code, release=self.release),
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


def screen_lines(served: ServedCatchments) -> list[dict[str, object]]:
    """
    The catchments' lines as the strip declares them (Nogat kit's ``screen-lines``).

    The citation of the release (L, the line naming its DOI) byte for byte, shown as its
    short form LK „Źródło: CAMELS-PL <version>, CC BY 4.0” with „CAMELS-PL <version>”
    linked to the release's DOI and „CC BY 4.0” to the licence (Nogat DEV §20, DEV-20.5,
    ECO-100), then LP („Dane CAMELS-PL zostały przetworzone”) in full: the build
    reprojected, repaired and simplified the boundaries (DEV-20.12, CC BY 4.0
    §3(a)(1)(B)). S and P of IMGW-PIB are the kit's own; the dialog keeps L in full.

    Parameters
    ----------
    served : ServedCatchments
        The current catchments.

    Returns
    -------
    list of dict
        L's ``text``, ``short`` and ``links`` (none when no line names the release's
        DOI), then LP's ``text`` where the version's lines hold it.
    """
    release = served.index.release
    version = str(release.get("version"))
    address = f"https://doi.org/{release.get('doi')}"
    lines = served.index.lines.attribution
    found: list[dict[str, object]] = []
    text = next((line for line in lines if address in line), None)
    if text is not None:
        short = str(message("legal.camels_screen_attribution", version=version))
        named = f"{message('legal.camels_short_name')} {version}"
        links = [[named, address], ["CC BY 4.0", LICENSE_URL]]
        found.append({"text": text, "short": short, "links": links})
    if PROCESSED in lines:
        found.append({"text": PROCESSED})
    return found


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
    A station's catchment as ``api/catchments/{code}`` answers it.

    Parameters
    ----------
    served : ServedCatchments
        The version as the instance serves it.
    code : str
        The gauge.
    stations : Mapping of str to StationFeature
        The stations of the GUI's catalogs (``code`` among them): a gauge upstream
        among them is a link.
    version : Mapping
        The version as the session names it (label, SHA-256, date).

    Returns
    -------
    dict
        ``station``, ``held`` (whether the version holds a catchment of it that the
        instance serves), the ``release`` read and the ``version``; of a catchment held
        also CAMELS-PL's ``name`` and ``water_body``, ``area_km2``, ``repaired``
        (GEOS's reason or null), the gauges ``upstream`` (``code``, ``name`` and
        ``river`` of the catalog, else CAMELS-PL's, ``area_km2``, ``station``: whether
        the catalogs hold it), the ``map`` (``tolerance_m`` of the gauge's outline and
        ``upstream_tolerance_m``, ``vertices``, the Feature ``catchment`` and the
        FeatureCollection ``upstream``), the ``files`` (``geojson``, ``gpkg``:
        ``file`` and ``url``), the ``license`` and the lines (S, P, L and LP with RD). A
        station without one is no error: the page asks of every gauge it may have one
        of, and says CAMELS-PL holds none.
    """
    index = served.index
    head = {"station": code, "release": dict(index.release), "version": dict(version)}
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
        "files": {
            fmt: {
                "file": catchment_file_name(code, fmt),
                "url": f"api/files/catchment/{code}?format={fmt}",
            }
            for fmt in FORMATS
        },
        "license": index.document.get("license"),
        **index.lines.fields(),
    }


def catchment_file(served: ServedCatchments, code: str, fmt: CatchmentFormat) -> bytes:
    """
    A served gauge's catchment as `export_catchments` writes it (GeoJSON or GeoPackage).

    Parameters
    ----------
    served : ServedCatchments
        The version as the instance serves it.
    code : str
        The gauge.
    fmt : {"geojson", "gpkg"}
        The format; a GeoPackage is written to a temporary file outside the root.

    Returns
    -------
    bytes
        The file, its gauges upstream reduced to those served.

    Raises
    ------
    GuiError
        ``not_found`` for a gauge the version holds no served catchment of.
    """
    served.summary(code)
    directory, root = served.index.directory, served.root
    if fmt == "gpkg":
        with tempfile.TemporaryDirectory(prefix="obserwator-gui-") as scratch:
            target = Path(scratch) / catchment_file_name(code, fmt)
            export_catchments(
                directory,
                root=root,
                station=code,
                format=fmt,
                output=target,
                keep=served.keep,
            )
            return target.read_bytes()
    lines = export_catchments(directory, root=root, station=code, keep=served.keep)
    return "".join(lines).encode("utf-8")
