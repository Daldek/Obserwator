"""
CAMELS-PL catchments in a GUI test root (ADR-037), offline.

`add_catchments` builds the catchments of ``kartograf.testing.build_camels_store`` into a
data root: six gauges of CAMELS-PL 2.1.0, nested as published (Wisła `WISLA` in
Ustroń-Obłaziec `USTRON` in Skoczów `SKOCZOW`, Górki Wielkie `GORKI` in Skoczów beside
Ustroń-Obłaziec), Wampierzów and Okuninka. The fixture root's IMGW-PIB catalog holds none
of them, so it then publishes a newer catalog version with each gauge as a hydrological
station at its CAMELS-PL point, named as CAMELS-PL names it (the other properties those
of the fixture's station 149190310). Needs the extra ``catchments``.
"""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

SKOCZOW, USTRON, GORKI, WISLA = "149180100", "149180110", "149180120", "149180140"
"""The nested gauges: Wisła in Ustroń-Obłaziec in Skoczów, Górki Wielkie in Skoczów."""
CATALOG_SLOT = "catalog:pl.imgw.stations"


def add_catchments(root: Path, work: Path) -> dict[str, list[float]]:
    """
    Build the catchments into ``root`` and add their gauges to its IMGW-PIB catalog.

    Parameters
    ----------
    root : Path
        A writable copy of the fixture root.
    work : Path
        An empty directory for Kartograf's store.

    Returns
    -------
    dict
        Each gauge's CAMELS-PL point ``[lon, lat]`` by its code.
    """
    from kartograf.testing import build_camels_store

    from obserwator.store import build_catchments, current_version
    from obserwator.store.catalog import _publish_version

    store = build_camels_store(work / "kartograf")
    report = build_catchments(root, kartograf_root=store.root)
    assert report.version is not None
    index = json.loads(report.version.read_text(encoding="utf-8"))
    entry = current_version(root, slot=CATALOG_SLOT)
    assert entry is not None and entry.version is not None
    path = Path(entry.version)
    sidecar = path.with_name(f"{path.name}.meta.json")
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    document = json.loads(path.read_text(encoding="utf-8"))
    model = next(f for f in document["features"] if f["id"] == "149190310")
    points = {}
    for code, item in sorted(index["catchments"].items()):
        feature = copy.deepcopy(model)
        feature["id"] = code
        feature["geometry"]["coordinates"] = list(item["point"])
        feature["properties"].update(
            station_code=code, name=item["name"], river=item["water_body"]
        )
        document["features"].append(feature)
        points[code] = list(item["point"])
    data = (json.dumps(document, ensure_ascii=False) + "\n").encode("utf-8")
    label = (date.today() + timedelta(days=1)).isoformat()
    meta = {
        **meta,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "extra": {
            **meta["extra"],
            "version": {**meta["extra"]["version"], "label": label},
        },
    }
    _publish_version(
        root,
        slot=path.parent.parent.relative_to(root).as_posix(),
        name=path.name,
        data=data,
        meta=meta,
        label=label,
    )
    return points
