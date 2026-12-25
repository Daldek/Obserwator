"""
The CAMELS-PL catchments of the GUI (ADR-037): the strip's lines and a gauge's files.

What a gauge's answer holds is `obserwator.store.catchment_map`'s, which the command
``catchments read`` gives too; the page's own are the addresses of its files.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Literal

from obserwator._file_names import catchment_file_name
from obserwator.messages import message
from obserwator.store import export_catchments
from obserwator.store.catchment_map import ServedCatchments
from obserwator.store.catchments import (
    FORMATS,
    LICENSE_URL,
)

CatchmentFormat = Literal["geojson", "gpkg"]
"""The formats of a gauge's catchment file (`export_catchments`)."""
PROCESSED = str(message("legal.camels_processed_attribution"))
"""LP, the line of the processing every catchments product carries (DEV-20.12)."""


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


def file_links(code: str) -> dict[str, dict[str, str]]:
    """The files of a gauge's catchment (``geojson``, ``gpkg``): name and address."""
    return {
        fmt: {
            "file": catchment_file_name(code, fmt),
            "url": f"api/files/catchment/{code}?format={fmt}",
        }
        for fmt in FORMATS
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
    ObserwatorError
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
