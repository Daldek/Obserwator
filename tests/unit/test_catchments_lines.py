"""
The lines of CAMELS-PL's catchments (ADR-037, #8), offline.

A build reprojects, repairs and simplifies CAMELS-PL's boundaries, so beside Kartograf's
sidecar lines (S, P, L and RD) every product of the catchments carries LP, „Dane
CAMELS-PL zostały przetworzone” (Nogat DEV-20.12, CC BY 4.0 §3(a)(1)(B)), right after L
(DEV-20.4): the version, its sidecar, each command's lines and both export formats. A
version built before LP (Obserwator 3.4.0) gains it when read.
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


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A Kartograf store of CAMELS-PL and a data root with its catchments built."""
    base = tmp_path_factory.mktemp("catchments-lines")
    store = build_camels_store(base / "kartograf")
    report = build_catchments(base / "data", kartograf_root=store.root)
    return base / "data", report


def without_lp(version):
    """
    Make a built version one of Obserwator 3.4.0, Kartograf's lines alone.

    Its ``catchments.json`` and sidecar rewritten, its directory renamed by the new
    checksum; returns the new ``catchments.json``.
    """
    index = json.loads(version.read_text(encoding="utf-8"))
    index["attribution"] = [line for line in index["attribution"] if line != LP]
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


def test_a_build_writes_lp_after_l_into_the_version_and_its_sidecar(built):
    _, report = built

    index = json.loads(report.version.read_text(encoding="utf-8"))
    meta = read_meta(report.version)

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


def test_a_version_built_without_lp_carries_it_when_read(built, tmp_path):
    root, _ = built
    old = tmp_path / "data"
    shutil.copytree(root, old)
    (built_version,) = old.glob("catchments/versions/*/*/catchments.json")
    version = without_lp(built_version)

    listed = run_command("catchments list", options={"root": old})
    exported = json.loads("".join(export_catchments(root=old, station=USTRON)))

    # The version keeps its bytes; what is read of it carries LP, after L
    assert json.loads(version.read_text(encoding="utf-8"))["attribution"] == [S, P, L]
    assert list(listed.attribution) == LINES
    assert exported["attribution"] == LINES
