"""
The lines of CAMELS-PL's catchments (ADR-037, #8, Nogat ECO-100), offline.

A build reprojects, repairs and simplifies CAMELS-PL's boundaries, so beside Kartograf's
sidecar lines (S, P, L and RD) every product of the catchments carries LP, „Dane
CAMELS-PL zostały przetworzone” (Nogat DEV-20.12, CC BY 4.0 §3(a)(1)(B)), right after L
(DEV-20.4): the version, its sidecar, each command's lines and both export formats. L is
the full citation of the release (ECO-100), as Kartograf 0.10's sidecar holds it; the L
of standards 1.2 to 1.5 in the sidecar of a store Kartograf 0.9 wrote, or in a version
built by Obserwator 3.4, is read as the full L. A version built before LP (Obserwator
3.4.0) gains it when read.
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
L = release_line("2.2.0")
LP = get_provider("CAMELS").processed_attribution
RD = "Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations"
LINES = [S, P, L, LP]
"""The catchments' lines in the order of DEV-20.4."""
OLD_L = (
    "Źródło danych: CAMELS-PL 2.2.0 (Brzezińska i in., 2026), "
    "https://doi.org/10.5281/zenodo.24725254, licencja CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/)"
)
"""L of standards 1.2 to 1.5, as Kartograf 0.9 and Obserwator 3.4 wrote it."""


def with_old_l(store):
    """Give both CAMELS-PL sidecars of a Kartograf store the L Kartograf 0.9 wrote."""
    for sidecar in (store / "hydro/pl_camels/country").glob("*.gpkg.meta.json"):
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        lines = [OLD_L if line == L else line for line in meta.pop("attribution")]
        del meta["terms_notice"]
        meta["extra"]["attribution"] = lines
        meta["license"]["attribution"] = ". ".join(lines)
        os.chmod(sidecar, 0o644)
        sidecar.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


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

    # Kartograf 0.10 gives the full L (its ADR-062 erratum 2); the build writes it
    assert L in kartograf["attribution"]
    assert OLD_L not in kartograf["attribution"]
    assert index["attribution"] == LINES
    assert index["terms_notice"] == [RD]
    assert meta.license.attribution == ". ".join(LINES)
    assert meta.extra["attribution"] == LINES


def test_a_build_from_a_store_of_kartograf_0_9_writes_the_full_l(tmp_path):
    store = build_camels_store(tmp_path / "kartograf")
    with_old_l(store.root)

    report = build_catchments(tmp_path / "data", kartograf_root=store.root)

    index = json.loads(report.version.read_text(encoding="utf-8"))
    assert index["attribution"] == LINES
    assert read_meta(report.version).extra["attribution"] == LINES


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
