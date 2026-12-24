"""REST serves CAMELS-PL's E-OBS datasets only with ``e_obs = "on"`` (ADR-036).

The release, the E-OBS forcing and the simulations (`ProviderAdapter.restricted`) are
``not_found`` (``details.reason`` ``restricted``) by an option or a version while
``[obserwator.instance]`` has ``e_obs`` off, its default also without the section;
``datasets list`` and ``store list`` leave them out. The G2DC-PL+ forcing is served.
The library reads every dataset. Offline, on the synthetic ZIP of
`obserwator.testing.build_camels_archive`.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.commands import run_command
from obserwator.config import settings
from obserwator.datasets import archive_files
from obserwator.fetch import DownloadResult
from obserwator.store import build_series, init_store, write_archive
from obserwator.testing import build_camels_archive, camels_releases

RELEASE = "pl.camels.release"
EOBS = "pl.camels.forcing_eobs_daily"
G2DC = "pl.camels.forcing_g2dc_daily"
SIMULATIONS = "pl.camels.simulations_daily"
GAUGE = "149180010"


@pytest.fixture
def server(monkeypatch, tmp_path):
    """
    A REST server on a raw root holding release 2.1.0 and a data root with its series.

    ``nogat.toml`` has no ``[obserwator.instance]``: the default instance.
    """
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    served_instance.cache_clear()
    raw = init_store(tmp_path / "raw").root
    data = init_store(tmp_path / "data", kind="data").root
    zipped = tmp_path / "release.zip"
    release = build_camels_archive(zipped, gauges=(GAUGE,))
    with camels_releases(release):
        (archive,) = archive_files(RELEASE)
        content = zipped.read_bytes()
        stored = write_archive(
            raw,
            archive=archive,
            response=DownloadResult(content, release.url, None, None, len(content)),
        )
        series = {
            key: build_series(data, raw_root=raw, dataset=key).version
            for key in (EOBS, G2DC, SIMULATIONS)
        }
        monkeypatch.setattr(settings, "root", data)
        monkeypatch.setattr(settings, "raw_root", raw)
        yield SimpleNamespace(
            raw=raw,
            data=data,
            config=config,
            client=TestClient(app),
            archive=stored.path.relative_to(raw).as_posix(),
            series={
                key: path.relative_to(data).as_posix() for key, path in series.items()
            },
        )
    served_instance.cache_clear()


def assert_restricted(answer, key, option):
    assert answer.status_code == 404
    problem = answer.json()
    assert problem["code"] == "not_found"
    assert problem["details"]["reason"] == "restricted"
    assert problem["details"]["option"] == option
    assert key in problem["detail"]


def test_restricted_datasets_are_not_found_by_their_options(server):
    client = server.client
    answers = [
        (client.get("/api/v1/datasets/files", params={"dataset": RELEASE}), RELEASE),
        (
            client.get(
                "/api/v1/store/check", params={"datasets": RELEASE, "release": "2.1.0"}
            ),
            RELEASE,
        ),
        (
            client.post("/api/v1/store/sync?check=true", json={"datasets": [RELEASE]}),
            RELEASE,
        ),
        (client.get("/api/v1/series/summary", params={"dataset": EOBS}), EOBS),
        (
            client.get("/api/v1/series/summary", params={"dataset": SIMULATIONS}),
            SIMULATIONS,
        ),
    ]

    for answer, key in answers:
        option = "datasets" if "/store/" in str(answer.url) else "dataset"
        assert_restricted(answer, key, option)
    # The G2DC-PL+ forcing is served; the library reads every series.
    served = client.get("/api/v1/series/summary", params={"dataset": G2DC})
    assert served.status_code == 200
    # One item per station and variable.
    assert {item["station_code"] for item in served.json()["result"]} == {GAUGE}
    read = run_command("series summary", options={"root": server.data, "dataset": EOBS})
    assert {item.station_code for item in read.result} == {GAUGE}


def test_versions_of_restricted_datasets_are_not_found_whether_they_exist_or_not(
    server,
):
    client = server.client
    archive, eobs = server.archive, server.series[EOBS]
    absent = eobs.replace(eobs.split("/")[3], "2026-01-01_00000000")

    for version, key in (
        (eobs, EOBS),
        (absent, EOBS),
        (server.series[SIMULATIONS], SIMULATIONS),
    ):
        answer = client.get(
            "/api/v1/series/summary",
            params={"version_path": version, "stations": GAUGE},
        )
        assert_restricted(answer, key, "version_path")
    exported = client.get(
        "/api/v1/store/export", params={"version_path": archive, "format": "jsonl"}
    )
    assert_restricted(exported, RELEASE, "version_path")
    served = client.get(
        "/api/v1/series/summary",
        params={"version_path": server.series[G2DC], "stations": GAUGE},
    )
    assert served.status_code == 200


def test_lists_leave_out_the_restricted_datasets(server):
    client = server.client

    listed = client.get("/api/v1/datasets/list", params={"provider": "CAMELS"})
    scanned = client.get("/api/v1/store/list", params={"kind": "series"})

    assert [item["key"] for item in listed.json()["result"]] == [G2DC]
    camels = [
        item["slot"]
        for item in scanned.json()["result"]
        if item["slot"].startswith("series:pl.camels.")
    ]
    assert camels == [f"series:{G2DC}"]
    # The library lists every dataset of the registry.
    keys = run_command("datasets list", options={"provider": "CAMELS"}).result
    assert [item.key for item in keys] == [RELEASE, EOBS, G2DC, SIMULATIONS]


def test_e_obs_on_serves_the_restricted_datasets(server):
    server.config.write_text('[obserwator.instance]\ne_obs = "on"\n', encoding="utf-8")
    served_instance.cache_clear()
    client = server.client

    summary = client.get("/api/v1/series/summary", params={"dataset": EOBS})
    version = client.get(
        "/api/v1/series/summary",
        params={"version_path": server.series[SIMULATIONS], "stations": GAUGE},
    )
    files = client.get(
        "/api/v1/datasets/files", params={"dataset": RELEASE, "release": "2.1.0"}
    )
    listed = client.get("/api/v1/datasets/list", params={"provider": "CAMELS"})

    assert summary.status_code == 200
    assert version.status_code == 200
    (archive,) = archive_files(RELEASE, release="2.1.0")
    assert [item["server_path"] for item in files.json()["result"]] == [
        archive.server_path
    ]
    assert [item["key"] for item in listed.json()["result"]] == [
        RELEASE,
        EOBS,
        G2DC,
        SIMULATIONS,
    ]
