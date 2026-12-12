"""
The adapter of LGT on its own (`obserwator.providers.lt.lgt`, ADR-049).

Its one file named by its server path, the points asked live from the export (served by
respx: any request no route answers fails the test), the files a download refuses, and
the station catalog it does not have yet, from the export recorded on 2026-12-12
(`tests.unit.test_parsing_lgt`).
"""

import httpx
import pytest
import respx

from obserwator._parsing.lgt import EXPORT_URL
from obserwator.datasets import (
    ArchiveFile,
    _archive_from_path,
    archive_files,
    get_dataset,
    get_provider,
)
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.providers.lt.lgt import ADAPTER
from obserwator.store import build_catalog, init_store
from tests.unit.test_parsing_lgt import fixture

LEVELS = get_dataset("lt.lgt.groundwater_levels")
PATH = (
    "get.data.gov.lt/datasets/gov/lgt/valstybinio_pozeminio_vlm_duomenys/"
    "PozeminioVandensLygis.csv.gz"
)


@pytest.fixture(autouse=True)
def configuration(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` of the test's own."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))


def test_the_export_maps_back_from_its_path_its_url_the_csv_export():
    archive = _archive_from_path(LEVELS.key, PATH)

    assert archive is not None
    assert (archive.dataset, archive.url, archive.station_code, archive.year) == (
        LEVELS.key,
        EXPORT_URL,
        None,
        None,
    )
    assert ADAPTER.station_file(LEVELS, "PozeminioVandensLygis.csv.gz") == archive
    assert ADAPTER.station_file(LEVELS, "PozeminioVandensLygis.csv") is None
    assert _archive_from_path(LEVELS.key, PATH.removesuffix(".gz")) is None


def test_lgt_is_a_groundwater_provider_kept_off_with_draft_lines():
    provider = get_provider("LGT")

    assert (provider.country, provider.key_prefix, provider.base_url) == (
        "LT",
        "lt.lgt",
        "https://",
    )
    assert provider.license.id == "CC-BY-4.0"
    assert provider.datasets == (
        "lt.lgt.groundwater_levels",
        "lt.lgt.groundwater_daily",
    )
    assert ADAPTER.kinds == ("groundwater",)
    assert not ADAPTER.served_by_default
    assert ADAPTER.publication_default(LEVELS.key) == "private"
    # The export is a station source: no annual archives of its own.
    with pytest.raises(ObserwatorValidationError):
        archive_files(LEVELS.key)


def test_the_live_points_are_those_of_the_export():
    assert ADAPTER.live_urls("hydro") == ADAPTER.live_urls("meteo") == []
    with respx.mock(assert_all_called=True) as router:
        router.get(EXPORT_URL).respond(content=fixture())

        found = ADAPTER.live_stations("groundwater", timeout=5.0)
        assert ADAPTER.live_stations("hydro", timeout=5.0) == []

        (call,) = router.calls
        assert call.request.headers["user-agent"].startswith("obserwator/")
        assert "gzip" in call.request.headers["accept-encoding"]
    assert [item.station_code for item in found] == [
        "LGT-837",
        "LGT-35965",
        "LGT-35997",
    ]
    assert ADAPTER.parse_station_list(fixture(), kind="meteo", filename="x") == []


async def test_the_async_live_points_are_the_same():
    with respx.mock(assert_all_called=True) as router:
        router.get(EXPORT_URL).respond(content=fixture())

        found = await ADAPTER.live_stations_async("groundwater", timeout=5.0)

    assert len(found) == 3


def test_a_download_of_another_file_is_refused_without_a_request():
    other = ArchiveFile(
        LEVELS.key,
        f"{PATH.rsplit('/', 1)[0]}/other.csv.gz",
        "https://get.data.gov.lt/other",
        None,
        None,
        None,
        "none",
        None,
        None,
    )

    with (
        respx.mock(assert_all_called=False),
        httpx.Client() as client,
        pytest.raises(ObserwatorDataError) as caught,
    ):
        ADAPTER.download(other, client=client, cancel=None)

    assert caught.value.details["url"] == "https://get.data.gov.lt/other"


def test_store_catalog_refuses_lgt_until_it_has_a_catalog(tmp_path):
    raw = init_store(tmp_path / "raw").root

    with pytest.raises(ObserwatorValidationError) as caught:
        build_catalog(tmp_path / "data", raw_root=raw, provider="LGT")

    assert caught.value.details["reason"] == "no_catalog"
    assert ADAPTER.catalog_sources(raw) == [] and ADAPTER.source_datasets() == []
