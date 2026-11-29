"""CAMELS-PL's ``--release`` in the command catalog (ADR-036).

Offline, on the synthetic ZIPs of `obserwator.testing.build_camels_archive`, pinned by
`obserwator.testing.camels_releases`.
"""

import pytest

from obserwator.commands import command_for_version, validate_command
from obserwator.datasets import archive_files
from obserwator.exceptions import ObserwatorError, ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.store import init_store, write_archive
from obserwator.testing import build_camels_archive, camels_releases

RELEASE = "pl.camels.release"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    """The test's spool and an empty ``nogat.toml``."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))


@pytest.fixture
def stored(tmp_path):
    """Releases 2.0.0 and 2.1.0 written into a raw root: their pins and versions."""
    raw = init_store(tmp_path / "raw").root
    releases = (
        build_camels_archive(tmp_path / "older.zip", version="2.0.0", days=3),
        build_camels_archive(tmp_path / "newer.zip", version="2.1.0"),
    )
    versions = {}
    with camels_releases(*releases):
        for release, name in zip(releases, ("older.zip", "newer.zip"), strict=True):
            (archive,) = archive_files(RELEASE, release=release.version)
            content = (tmp_path / name).read_bytes()
            response = DownloadResult(content, release.url, None, None, len(content))
            written = write_archive(raw, archive=archive, response=response)
            versions[release.version] = written.path
    return raw, releases, versions


def test_a_stored_release_is_synced_again_by_its_release(stored):
    raw, releases, versions = stored

    with camels_releases(*releases):
        calls = {
            release: command_for_version(path) for release, path in versions.items()
        }

    for release, call in calls.items():
        assert call.command == "store sync"
        assert call.options == {
            "root": str(raw),
            "datasets": [RELEASE],
            "release": release,
        }


def test_a_stored_release_no_longer_supported_is_not_rebuildable(stored):
    _, releases, versions = stored

    with camels_releases(releases[1]), pytest.raises(ObserwatorError) as raised:
        command_for_version(versions["2.0.0"])

    assert raised.value.code == "unsupported"


def test_release_is_a_selector_a_store_sync_plan_excludes(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text("{}", encoding="utf-8")

    with pytest.raises(ObserwatorValidationError) as raised:
        validate_command("store sync", options={"plan": plan, "release": "2.1.0"})

    assert raised.value.details["option"] == "release"


@pytest.mark.parametrize("command", ["store check", "store sync"])
def test_release_of_a_dataset_not_published_in_releases_is_refused(command):
    options = {"datasets": ["pl.imgw.hydro_daily"], "years": "2024", "release": "2.1.0"}

    with pytest.raises(ObserwatorValidationError) as raised:
        validate_command(command, options=options)

    assert (raised.value.details["option"], raised.value.details["reason"]) == (
        "release",
        "not_released",
    )
