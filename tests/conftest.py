"""
Shared pytest fixtures for Obserwator tests.
"""

import atexit
import os
import shutil
import sys
import tempfile

import pytest

# Keep the servers' logs of the whole session out of the user's state directory.
# ``obserwator.config.settings`` and the log of ``obserwator.api.main``
# (``<state_dir>/obserwator/logs``) are made when first imported, which the conftest
# files below this one do before any hook or fixture runs, so the variable is set when
# this file is imported; the servers that tests start as programs inherit it. A test
# that checks the logs gives its own ``OBSERWATOR_STATE_DIR`` or ``ServerLog``. The
# directory goes when the session's process ends, also after a collection error.
_STATE_ENV = "OBSERWATOR_STATE_DIR"
_SESSION_STATE = tempfile.mkdtemp(prefix="obserwator-tests-state-")
os.environ[_STATE_ENV] = _SESSION_STATE
atexit.register(shutil.rmtree, _SESSION_STATE, ignore_errors=True)

# So is the cache directory: a fixture of the session or of a module runs before the
# directory of each test (`isolated_pmaxtp`) is set.
_CACHE_ENV = "OBSERWATOR_CACHE_DIR"
_SESSION_CACHE = tempfile.mkdtemp(prefix="obserwator-tests-cache-")
os.environ[_CACHE_ENV] = _SESSION_CACHE
atexit.register(shutil.rmtree, _SESSION_CACHE, ignore_errors=True)

# Nor does the user's ``nogat.toml`` reach the session: its settings (the roots, the
# publication of the captures in ``[obserwator.capture]``) would decide what tests see,
# so a suite passing on one machine fails on another. ``NOGAT_CONFIG`` names an empty
# file in place of the user configuration directory's, on every platform, before the
# settings are first imported; the programs that tests start inherit it. A test that
# needs a setting gives its own file.
_CONFIG_ENV = "NOGAT_CONFIG"
_SESSION_CONFIG = tempfile.mkdtemp(prefix="obserwator-tests-config-")
os.environ[_CONFIG_ENV] = os.path.join(_SESSION_CONFIG, "nogat.toml")
with open(os.environ[_CONFIG_ENV], "w", encoding="utf-8"):
    pass
# The key files stand in the user configuration directory wherever NOGAT_CONFIG points
# (Nogat DEV-13.1): the machine's own must not reach the tests either.
os.environ["XDG_CONFIG_HOME"] = _SESSION_CONFIG
atexit.register(shutil.rmtree, _SESSION_CONFIG, ignore_errors=True)

# The builds keep their scratch in the session's temporary directory: where nothing
# names one they would make ``<root>-scratch`` beside each test's data root (ADR-048
# D13), among the files tests compare. The variable names tempfile's own directory;
# the programs that tests start inherit it. A test of that default removes it.
os.environ.setdefault("TMPDIR", tempfile.gettempdir())


@pytest.fixture(autouse=True)
def isolated_reference_dir(tmp_path_factory, monkeypatch):
    """Point ``settings.data_dir`` at an empty directory for every test.

    Local IMGW-PIB reference data (``python -m obserwator.reference_data``) must not
    leak into tests; a test that needs such a file writes it into this directory.
    """
    from obserwator.config import settings

    data_dir = tmp_path_factory.mktemp("data")
    monkeypatch.setattr(settings, "reference_dir", data_dir)
    return data_dir


@pytest.fixture(autouse=True)
def isolated_pmaxtp(tmp_path_factory, monkeypatch):
    """Each test starts without PMAXTP kept in ``cache_dir`` or in the user's raw root."""
    monkeypatch.setenv(_CACHE_ENV, str(tmp_path_factory.mktemp("cache")))
    if "OBSERWATOR_RAW_ROOT" not in os.environ:
        monkeypatch.setenv("OBSERWATOR_DATA_DIR", str(tmp_path_factory.mktemp("home")))


@pytest.fixture(autouse=True)
def fresh_provider_cache():
    """No answer the REST server kept of a provider reaches the next test."""
    server = sys.modules.get("obserwator.api.main")
    if server is not None:
        server.app.state.live = server.LiveCache(log=server.SERVER_LOG)


@pytest.fixture(scope="session")
def fixture_roots(tmp_path_factory):
    """
    The ``complete_pl_cz`` roots of ``obserwator.testing``, built once per session.

    The raw root and the data root built from it (ADR-017); never written, a
    test copies them to mutate.
    """
    from obserwator.testing import build_fixture_store

    base = tmp_path_factory.mktemp("fixture")
    return build_fixture_store(
        base / "raw", data_root=base / "data", variant="complete_pl_cz"
    )


@pytest.fixture(scope="session")
def fixture_root(fixture_roots):
    """The data root of the fixture roots (series, station catalogs): a ``Path``."""
    return fixture_roots.data.root


@pytest.fixture(scope="session")
def fixture_raw_root(fixture_roots):
    """The raw root of the fixture roots (archives, station sources): a ``Path``."""
    return fixture_roots.raw.root


@pytest.fixture(scope="session")
def kartograf_root(tmp_path_factory):
    """A Kartograf store of CAMELS-PL's catchments and gauges (Kartograf's fixture, ADR-037)."""
    from kartograf.testing import build_camels_store

    return build_camels_store(tmp_path_factory.mktemp("kartograf") / "kartograf").root


@pytest.fixture(scope="session")
def groundwater_roots(tmp_path_factory):
    """
    The ``groundwater`` roots of ``obserwator.testing``, built once per session.

    ``complete_pl_cz`` and ČHMÚ's bore ``0-203-1-VP0624`` and spring
    ``0-203-1-PP0744`` (ADR-032); never written, a test copies them to mutate.
    """
    from obserwator.testing import build_fixture_store

    base = tmp_path_factory.mktemp("fixture-groundwater")
    return build_fixture_store(
        base / "raw", data_root=base / "data", variant="groundwater"
    )


@pytest.fixture(scope="session")
def groundwater_pl_roots(tmp_path_factory):
    """
    The ``groundwater_pl`` roots of ``obserwator.testing``, built once per session.

    ``groundwater`` and PIG-PIB's recorded points, October 2026's readings, a
    night's capture of ``mwp_auto``, both series and the PIG catalog (ADR-035);
    never written, a test copies them to mutate.
    """
    from obserwator.testing import build_fixture_store

    base = tmp_path_factory.mktemp("fixture-groundwater-pl")
    return build_fixture_store(
        base / "raw", data_root=base / "data", variant="groundwater_pl"
    )


@pytest.fixture(scope="session")
def camels_root(fixture_root, tmp_path_factory):
    """
    A copy of the fixture data root with CAMELS-PL (ADR-036), built once per session.

    A synthetic release (`obserwator.testing.build_camels_archive`, four days from
    2000-10-30) of two gauges, written into a raw root of its own: ``149190310``, the
    fixture root's IMGW-PIB hydrological station, and ``149180010``, which the fixture
    root's IMGW-PIB catalog does not hold; CAMELS-PL's catalog and its three series
    built from it. Never written: a test copies it to mutate.
    """
    from datetime import date

    from obserwator.datasets import archive_files
    from obserwator.fetch import DownloadResult
    from obserwator.store import build_catalog, build_series, init_store, write_archive
    from obserwator.testing import build_camels_archive, camels_releases

    base = tmp_path_factory.mktemp("fixture-camels")
    data = base / "data"
    shutil.copytree(fixture_root, data)
    raw = init_store(base / "raw").root
    path = base / "CAMELS_PL_2.1.zip"
    release = build_camels_archive(
        path, gauges=("149190310", "149180010"), first=date(2000, 10, 30), days=4
    )
    with camels_releases(release):
        (archive,) = archive_files("pl.camels.release")
        payload = path.read_bytes()
        response = DownloadResult(payload, release.url, None, None, len(payload))
        write_archive(raw, archive=archive, response=response)
        for dataset in (
            "pl.camels.forcing_eobs_daily",
            "pl.camels.forcing_g2dc_daily",
            "pl.camels.simulations_daily",
        ):
            build_series(data, raw_root=raw, dataset=dataset)
        build_catalog(data, raw_root=raw, provider="CAMELS")
    return data


@pytest.fixture(scope="session")
def sea_root(fixture_root, tmp_path_factory):
    """
    A copy of the fixture data root with Copernicus Marine (ADR-047), built once per session.

    `tests.unit.gui.sea.add_sea`: CMEMS's catalog of eight sea platforms, the tide gauge
    ``CMEMS-Drogden``'s hourly series (2019-12 and 2026-11) and the mooring
    ``CMEMS-DrogdenCU``'s profiles of November 2026. Never written: a test copies it to
    mutate.
    """
    from tests.unit.gui.sea import add_sea

    base = tmp_path_factory.mktemp("fixture-sea")
    data = base / "data"
    shutil.copytree(fixture_root, data)
    config = base / "nogat.toml"
    config.write_text("", encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("NOGAT_CONFIG", str(config))
        patch.setenv("OBSERWATOR_STATE_DIR", str(base / "state"))
        add_sea(data, base / "sea")
    return data


# Sample PMAXTP API response
@pytest.fixture
def pmaxtp_api_response():
    """Sample response from PMAXTP API."""
    return {
        "data": {
            "ks": {
                "5": {"1": 8.5, "2": 7.2, "5": 5.8, "10": 4.9, "20": 4.0, "50": 2.9},
                "10": {"1": 12.1, "2": 10.3, "5": 8.3, "10": 7.0, "20": 5.7, "50": 4.1},
                "15": {
                    "1": 14.8,
                    "2": 12.6,
                    "5": 10.2,
                    "10": 8.6,
                    "20": 7.0,
                    "50": 5.1,
                },
                "30": {
                    "1": 20.5,
                    "2": 17.5,
                    "5": 14.1,
                    "10": 11.9,
                    "20": 9.7,
                    "50": 7.0,
                },
                "60": {
                    "1": 28.4,
                    "2": 24.2,
                    "5": 19.5,
                    "10": 16.5,
                    "20": 13.4,
                    "50": 9.7,
                },
            },
            "sg": {
                "5": {"1": 9.0, "2": 7.6, "5": 6.1, "10": 5.2, "20": 4.2, "50": 3.1},
                "10": {"1": 12.8, "2": 10.9, "5": 8.8, "10": 7.4, "20": 6.0, "50": 4.4},
                "15": {
                    "1": 15.6,
                    "2": 13.3,
                    "5": 10.8,
                    "10": 9.1,
                    "20": 7.4,
                    "50": 5.4,
                },
            },
            "rb": {
                "5": {"1": 0.5, "2": 0.4, "5": 0.3, "10": 0.3, "20": 0.2, "50": 0.2},
                "10": {"1": 0.7, "2": 0.6, "5": 0.5, "10": 0.4, "20": 0.3, "50": 0.3},
                "15": {"1": 0.8, "2": 0.7, "5": 0.6, "10": 0.5, "20": 0.4, "50": 0.3},
            },
        }
    }
