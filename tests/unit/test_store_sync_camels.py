"""store check|sync of CAMELS-PL's release: one ZIP streamed into the raw root (ADR-036).

Offline, on the synthetic ZIPs of `obserwator.testing.build_camels_archive`, to which
`obserwator.testing.camels_releases` pins the supported releases; Zenodo (the ZIP's
HEAD and GET, the concept record) is mocked with respx, and any other request fails.
"""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
import respx

from obserwator import _camels
from obserwator._parsing.camels import layout_error
from obserwator.attribution import release_line
from obserwator.datasets import archive_files
from obserwator.exceptions import ObserwatorValidationError
from obserwator.fetch import DownloadResult, download_archives
from obserwator.messages import message
from obserwator.store import (
    check_store,
    init_store,
    read_archive,
    sync_store,
    write_archive,
)
from obserwator.testing import build_camels_archive, camels_releases

RELEASE = "pl.camels.release"
GAUGES = ("149180010", "149180020")
NAME = "CAMELS_PL_2.1.zip"
CONCEPT = f"{_camels.ZENODO}{_camels.RECORDS_PATH}/{_camels.CONCEPT_RECORD}"
MODIFIED = "Sun, 11 Oct 2026 09:12:44 GMT"
LATER = "Mon, 12 Oct 2026 07:00:00 GMT"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    """The test's spool and an empty ``nogat.toml``."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))


@pytest.fixture
def zipped(tmp_path):
    """The synthetic ZIP of 2.1.0 and the release pinned to its bytes."""
    path = tmp_path / NAME
    return path, build_camels_archive(path, gauges=GAUGES)


@pytest.fixture
def zenodo():
    with respx.mock(assert_all_called=False) as mock:
        yield mock


def concept(version):
    """The concept record's answer naming ``version`` the newest release."""
    return httpx.Response(200, json={"id": 99999999, "metadata": {"version": version}})


def serve(mock, release, data, *, modified=MODIFIED, length=None, record=None):
    """Zenodo answers the release's HEAD and GET with ``data``, and the concept record."""
    head = mock.head(release.url).mock(
        return_value=httpx.Response(
            200,
            headers={
                "Last-Modified": modified,
                "Content-Length": str(len(data) if length is None else length),
            },
        )
    )
    get = mock.get(release.url).mock(
        return_value=httpx.Response(
            200, headers={"Last-Modified": modified}, content=data
        )
    )
    answer = concept(release.version) if record is None else record
    mock.get(CONCEPT).mock(return_value=answer)
    return head, get


def pinned(data, release):
    """``release`` pinned to ``data``: its own length and checksums."""
    return replace(
        release,
        size=len(data),
        md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def sidecar(path):
    return json.loads(path.with_name(f"{path.name}.meta.json").read_text("utf-8"))


def test_a_sync_stores_the_pinned_release_streamed_and_keeps_it_on_the_same_signal(
    tmp_path, zipped, zenodo
):
    path, release = zipped
    data = path.read_bytes()
    raw = tmp_path / "raw"
    _, get = serve(zenodo, release, data)
    notices = []

    with camels_releases(release):
        first = sync_store(raw, datasets=[RELEASE], on_notice=notices.append)
        again = sync_store(raw, datasets=[RELEASE])
        line = release_line("2.1.0")

    (item,) = first.items
    assert item.status == "new"
    assert item.slot == f"archive:{RELEASE}:23275336/files/{NAME}"
    meta = sidecar(item.version)
    assert item.version.read_bytes() == data
    assert meta["size_bytes"] == release.size == len(data)
    assert meta["sha256"] == release.sha256
    assert meta["license"]["attribution"] == line
    assert meta["extra"]["http"]["last_modified"] == MODIFIED
    assert meta["extra"]["http"]["content_length"] == len(data)
    assert [(file.size_bytes, file.sha256) for file in first.files] == [
        (release.size, release.sha256)
    ]
    assert [entry.name for entry in item.version.parent.parent.iterdir()] == [
        item.version.parent.name
    ]
    assert list((raw / ".incoming").iterdir()) == []
    (terms,) = [notice for notice in notices if notice.code == "license_terms"]
    assert line in terms.message
    (kept,) = again.items
    assert (kept.status, kept.version) == ("unchanged", item.version)
    assert get.call_count == 1


def without_simulations(source: Path, target: Path) -> bytes:
    """A ZIP of ``source`` that lacks the simulations of its second gauge."""
    with ZipFile(source) as whole, ZipFile(target, "w") as partial:
        for info in whole.infolist():
            if not info.filename.endswith(f"discharge_sim_{GAUGES[1]}.csv"):
                partial.writestr(info, whole.read(info))
    return target.read_bytes()


def refused(case, path, release, tmp_path):
    """Bytes Zenodo serves, the release pinned then, and what the refusal names."""
    good = path.read_bytes()
    if case == "size":
        data = good[:-1]
        problem = message("camels.layout_size", size=len(data), expected=release.size)
        return data, release, problem
    if case == "md5":
        flipped = bytearray(good)
        flipped[100] ^= 0xFF
        data = bytes(flipped)
        found = hashlib.md5(data, usedforsecurity=False).hexdigest()
        problem = message(
            "camels.layout_checksum", algorithm="MD5", found=found, expected=release.md5
        )
        return data, release, problem
    data = without_simulations(path, tmp_path / "partial.zip")
    problem = message("camels.layout_gauges", first="eobs", second="simulations")
    return data, pinned(data, release), problem


@pytest.mark.parametrize("case", ["size", "md5", "layout"])
def test_b_bytes_other_than_the_pinned_release_are_refused_and_nothing_is_written(
    tmp_path, zipped, zenodo, case
):
    path, release = zipped
    data, pin, problem = refused(case, path, release, tmp_path)
    raw = tmp_path / "raw"
    serve(zenodo, pin, data)

    with camels_releases(pin):
        report = sync_store(raw, datasets=[RELEASE])

    (item,) = report.items
    expected = layout_error(_camels.CAMELS_PL, pin, problem)
    assert (item.status, item.error_code) == ("failed", expected.code)
    assert item.error == expected.detail
    assert report.files == ()
    # The new root got its marker; no version, no slot, nothing left in .incoming.
    assert sorted(entry.name for entry in raw.iterdir()) == [
        ".incoming",
        "obserwator-store.json",
    ]
    assert list((raw / ".incoming").iterdir()) == []


@pytest.mark.parametrize("mode", ["output_dir", "root"])
def test_b_a_download_refuses_the_release_before_it_writes_it(
    tmp_path, zipped, zenodo, mode
):
    path, release = zipped
    data, pin, problem = refused("md5", path, release, tmp_path)
    target = tmp_path / "target"
    serve(zenodo, pin, data)

    with camels_releases(pin):
        report = download_archives(RELEASE, **{mode: target})

    (item,) = report.items
    expected = layout_error(_camels.CAMELS_PL, pin, problem)
    assert (item.status, item.error, item.error_code) == (
        "failed",
        expected.detail,
        expected.code,
    )
    assert report.files == ()
    left = sorted(entry.relative_to(target).as_posix() for entry in target.rglob("*"))
    assert left == (
        [] if mode == "output_dir" else [".incoming", "obserwator-store.json"]
    )


def test_c_check_plans_the_release_by_head_alone_and_names_a_newer_release(
    tmp_path, zipped, zenodo
):
    path, release = zipped
    data = path.read_bytes()
    raw = tmp_path / "raw"
    head, get = serve(zenodo, release, data, record=concept("9.0.0"))
    notices = []

    with camels_releases(release):
        plan = check_store(raw, datasets=[RELEASE], on_notice=notices.append)

    (item,) = plan.items
    assert item.archive == archive_files(RELEASE, release="2.1.0")[0]
    assert (item.status, item.signal, item.local_path) == ("missing", "head", None)
    assert (item.remote_etag, item.remote_last_modified, item.content_length) == (
        None,
        MODIFIED,
        len(data),
    )
    assert plan.requests == {"made": 2, "planned": 2}
    assert head.call_count == 1 and not get.called
    (notice,) = notices
    assert (notice.level, notice.code) == ("warning", "newer_release")
    assert "9.0.0" in notice.message
    assert not raw.exists()


@pytest.mark.parametrize(
    ("modified", "extra", "status"),
    [(MODIFIED, 0, "current"), (LATER, 0, "newer"), (MODIFIED, 1, "newer")],
)
def test_c_check_compares_last_modified_and_length_and_reports_a_failed_concept(
    tmp_path, zipped, zenodo, modified, extra, status
):
    path, release = zipped
    data = path.read_bytes()
    raw = init_store(tmp_path / "raw").root
    serve(
        zenodo,
        release,
        data,
        modified=modified,
        length=len(data) + extra,
        record=httpx.Response(500),
    )
    notices = []

    with camels_releases(release):
        (archive,) = archive_files(RELEASE)
        response = DownloadResult(data, release.url, None, MODIFIED, len(data))
        stored = write_archive(raw, archive=archive, response=response).path
        plan = check_store(raw, datasets=[RELEASE], on_notice=notices.append)

    (item,) = plan.items
    assert item.status == status
    assert item.local_path == stored.relative_to(raw)
    (notice,) = notices
    assert (notice.level, notice.code) == ("warning", "concept_failed")
    assert "HTTP 500" in notice.message


def test_c_check_takes_the_release_asked(tmp_path, zenodo):
    older = build_camels_archive(tmp_path / "CAMELS_PL_2.0.zip", version="2.0.0")
    newer = build_camels_archive(tmp_path / NAME)
    serve(zenodo, older, (tmp_path / "CAMELS_PL_2.0.zip").read_bytes())

    with camels_releases(older, newer):
        plan = check_store(tmp_path / "raw", datasets=[RELEASE], release="2.0.0")

    (item,) = plan.items
    assert item.archive.server_path == older.server_path
    assert item.status == "missing"


@pytest.mark.parametrize(
    ("options", "reason", "named"),
    [
        ({"datasets": [RELEASE], "release": "2.0.0"}, "unknown_release", "2.0.0"),
        (
            {"datasets": ["pl.imgw.hydro_daily"], "years": [2024], "release": "2.1.0"},
            "not_released",
            "pl.imgw.hydro_daily",
        ),
    ],
)
def test_d_a_release_not_pinned_or_for_another_dataset_is_refused_before_a_request(
    tmp_path, zipped, zenodo, options, reason, named
):
    _, release = zipped
    raw = tmp_path / "raw"

    with camels_releases(release), pytest.raises(ObserwatorValidationError) as caught:
        sync_store(raw, **options)

    assert caught.value.details == {
        "option": "release",
        "value": options["release"],
        "reason": reason,
    }
    assert named in caught.value.detail
    assert not zenodo.calls
    assert not raw.exists()


def test_e_read_archive_refuses_the_stored_release_before_reading_it(
    tmp_path, zipped, zenodo
):
    path, release = zipped
    raw = tmp_path / "raw"
    serve(zenodo, release, path.read_bytes())
    with camels_releases(release):
        (item,) = sync_store(raw, datasets=[RELEASE]).items
    # Bytes that no longer match the sidecar: a read of them would fail on that.
    item.version.write_bytes(b"")

    with pytest.raises(ObserwatorValidationError) as caught:
        read_archive(item.version.parent)

    assert caught.value.details == {"dataset": RELEASE, "reason": "needs_series"}
    assert caught.value.detail == message(
        "camels.needs_series", name=NAME, provider="CAMELS"
    )
