"""
The lines of CAMELS-PL's catchments (ADR-037, #8, Nogat ECO-100), offline.

A build reprojects, repairs and simplifies CAMELS-PL's boundaries, so beside Kartograf's
sidecar lines (S, P, L and RD) every product of the catchments carries LP, „Dane
CAMELS-PL zostały przetworzone” (Nogat DEV-20.12, CC BY 4.0 §3(a)(1)(B)), right after L
(DEV-20.4): the version, its sidecar, each command's lines and both export formats. L is
the full citation of the release (ECO-100), though Kartograf 0.9's sidecar holds the L
of standards 1.2 to 1.5. A version built before LP (Obserwator 3.4.0) gains it when
read, and one built by Obserwator 3.4 is read with the full L.
"""

import hashlib
import json
import os
import shutil
import sqlite3

import pytest

pytest.importorskip("kartograf")

from kartograf.testing import build_camels_store

from obserwator.attribution import attribution, release_line
from obserwator.commands import run_command
from obserwator.datasets import get_provider
from obserwator.store import build_catchments, export_catchments, read_meta

USTRON = "149180110"
S, P = attribution("imgw").attribution
L = release_line("2.1.0")
LP = get_provider("CAMELS").processed_attribution
RD = "Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations"
LINES = [S, P, L, LP]
"""The catchments' lines in the order of DEV-20.4."""
OLD_L = (
    "Źródło danych: CAMELS-PL 2.1.0 (Brzezińska i in., 2026), "
    "https://doi.org/10.5281/zenodo.23275336, licencja CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/)"
)
"""L of standards 1.2 to 1.5, as Kartograf 0.9 and Obserwator 3.4 wrote it."""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A Kartograf store of CAMELS-PL and a data root with its catchments built."""
    base = tmp_path_factory.mktemp("catchments-lines")
    store = build_camels_store(base / "kartograf")
    report = build_catchments(base / "data", kartograf_root=store.root)
    return base / "data", report


def as_built_by(version, lines):
    """
    Make a built version one of an earlier Obserwator, written with other ``lines``.

    Its ``catchments.json`` and sidecar rewritten, its directory renamed by the new
    checksum; returns the new ``catchments.json``.
    """
    index = json.loads(version.read_text(encoding="utf-8"))
    index["attribution"] = lines
    data = json.dumps(index, ensure_ascii=False).encode("utf-8")
    sidecar = version.with_name(f"{version.name}.meta.json")
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    sha = hashlib.sha256(data).hexdigest()
    meta["sha256"] = sha
    meta["size_bytes"] = len(data)
    meta["license"]["attribution"] = ". ".join(index["attribution"])
    meta["extra"]["attribution"] = index["attribution"]
    for path, content in (
        (version, data),
        (sidecar, json.dumps(meta, ensure_ascii=False).encode("utf-8")),
    ):
        os.chmod(path, 0o644)
        path.write_bytes(content)
    directory = version.parent
    label = directory.name.rsplit("_", 1)[0]
    renamed = directory.rename(directory.with_name(f"{label}_{sha[:8]}"))
    return renamed / version.name


def gpkg_lines(path):
    """The lines of a GeoPackage: of each feature and of the layer's description."""
    connection = sqlite3.connect(path)
    try:
        features = connection.execute("SELECT attribution FROM catchments").fetchall()
        (description,) = connection.execute(
            "SELECT description FROM gpkg_contents WHERE table_name = 'catchments'"
        ).fetchone()
    finally:
        connection.close()
    return [text.split("\n") for (text,) in features], description.split("\n")


def test_a_build_writes_the_full_l_and_lp_after_it_into_the_version_and_its_sidecar(
    built,
):
    root, report = built
    sidecar = root.parent / "kartograf/hydro/pl_camels/country"
    kartograf = json.loads(
        (sidecar / "pl_catchments.gpkg.meta.json").read_text(encoding="utf-8")
    )

    index = json.loads(report.version.read_text(encoding="utf-8"))
    meta = read_meta(report.version)

    # Kartograf 0.9 gives the L of standards 1.2 to 1.5; the build writes the full L
    assert OLD_L in kartograf["extra"]["attribution"]
    assert index["attribution"] == LINES
    assert index["terms_notice"] == [RD]
    assert meta.license.attribution == ". ".join(LINES)
    assert meta.extra["attribution"] == LINES


def test_the_commands_and_both_exports_carry_lp(built, tmp_path):
    root, _ = built

    listed = run_command("catchments list", options={"root": root})
    exported = json.loads("".join(export_catchments(root=root, station=USTRON)))
    target = tmp_path / "obserwator_catchments.gpkg"
    export_catchments(root=root, format="gpkg", output=target)
    features, description = gpkg_lines(target)

    assert list(listed.attribution) == LINES
    assert list(listed.terms_notice) == [RD]
    assert exported["attribution"] == LINES
    assert features and all(lines == LINES for lines in features)
    assert description == [*LINES, RD]


@pytest.mark.parametrize(
    "stored",
    [[S, P, OLD_L], [S, P, OLD_L, LP], [S, P, L]],
    ids=["3.4.0", "3.4.1", "without-lp"],
)
def test_a_version_of_an_earlier_build_is_read_with_the_full_l_and_lp(
    built, tmp_path, stored
):
    root, _ = built
    old = tmp_path / "data"
    shutil.copytree(root, old)
    (built_version,) = old.glob("catchments/versions/*/*/catchments.json")
    version = as_built_by(built_version, stored)

    listed = run_command("catchments list", options={"root": old})
    exported = json.loads("".join(export_catchments(root=old, station=USTRON)))
    target = tmp_path / "obserwator_catchments.gpkg"
    export_catchments(root=old, format="gpkg", output=target)
    features, description = gpkg_lines(target)

    # The version keeps its bytes until rebuilt; what is read of it carries the full L
    # and LP after it (#8, ECO-100)
    assert json.loads(version.read_text(encoding="utf-8"))["attribution"] == stored
    assert list(listed.attribution) == LINES
    assert exported["attribution"] == LINES
    assert features and all(lines == LINES for lines in features)
    assert description == [*LINES, RD]
