"""
The records of use of Copernicus Marine's licence 2.6 (`obserwator.use_records`, ADR-047).

What a successful answer serves (`served_use`) is asked of plain options and of an
archive version the writer stored from a fixture file of ``tests/fixtures/cmems``. The
counts (`UseRecords`) run on an injected clock and are read back from
``use-records.jsonl`` as exact lines. The REST API runs its lifespan in a
`fastapi.testclient.TestClient` on a data root whose CMEMS series was built from the
fixture files, and on the session's IMGW-PIB fixture root; its records are read from
``<data_dir>/obserwator`` after shutdown. The GUI's `_used` is called with a request of
an app built by `build_app`, its lifespan running; its routes are asked on a data root of
CMEMS's catalog and series (`tests.unit.gui.sea.add_sea`) served with CMEMS on, its
records read from its directory after shutdown.
"""

import json
import logging
import os
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response

from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.config import settings
from obserwator.gui._app import _used, build_app
from obserwator.gui._config import GuiConfig
from obserwator.instance import default_instance, parse_instance
from obserwator.store import build_series, init_store
from obserwator.use_records import USE_RECORDS_FILE, UseRecords, served_use
from tests.unit.gui.sea import DROGDEN as SEA_GAUGE
from tests.unit.gui.sea import METER as SEA_METER
from tests.unit.gui.sea import add_sea
from tests.unit.test_parsing_cmems import DROGDEN, fixture
from tests.unit.test_provider_cmems import MONTHLY, archive_of, store

TIDE_GAUGE = "xx.cmems.tide_gauge_hourly"
ANALYSES = "xx.cmems.analyses"
IMGW_DAILY = "pl.imgw.hydro_daily"
IMGW_HYDRO = "149190310"
SERIES_VERSION = "series/versions/cmems_tide_gauge_hourly/2026-11/2026-12-06_edad16ba"
# An answer that shows a series is a ``series`` use, one that is a file ``files``.
USES = (
    ("series read", "series"),
    ("series summary", "series"),
    ("series select", "series"),
    ("profiles read", "series"),
    ("series export", "files"),
    ("series hec", "files"),
)
SERIES_COMMANDS = tuple(command for command, _ in USES)


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch):
    """An empty ``nogat.toml``, a state directory of the test's, no server roots."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    for name, value in (
        ("root", None),
        ("raw_root", None),
        ("store_writes_enabled", False),
        ("store_write_token", None),
    ):
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data_dir")
    served_instance.cache_clear()
    yield
    served_instance.cache_clear()


def at(*moments):
    """A clock giving each moment once, in order."""
    stamps = iter([moment.timestamp() for moment in moments])
    return lambda: next(stamps)


def lines(path):
    return path.read_text(encoding="utf-8").splitlines()


@pytest.fixture
def raw(tmp_path):
    """A raw root holding the fixture tide gauge's month, November 2026."""
    root = init_store(tmp_path / "raw").root
    store(root, archive_of(MONTHLY, f"TG/202611/{DROGDEN}"), fixture(DROGDEN))
    return root


# --------------------------------------------------------------------------
# What an answer serves
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("command", "use"), USES)
@pytest.mark.parametrize(
    "options",
    [
        {"dataset": TIDE_GAUGE},
        {"dataset": "cmems_tide_gauge_hourly"},
        {"version_path": SERIES_VERSION},
        {"version_path": f"/srv/obserwator/{SERIES_VERSION}"},
        {"version_path": f"{SERIES_VERSION}/stations/CMEMS-Drogden.parquet"},
    ],
    ids=["key", "slug", "version", "absolute_version", "file_of_a_version"],
)
def test_an_answer_of_a_cmems_series_is_a_series_or_a_file_use_of_it(
    command, use, options
):
    assert served_use(command, options) == (use, TIDE_GAUGE)


def test_a_profiles_version_names_its_dataset():
    version = "profiles/versions/cmems_adcp_profiles/2026-11/2026-12-06_0123abcd"

    assert served_use("profiles read", {"version_path": version}) == (
        "series",
        "xx.cmems.adcp_profiles",
    )


@pytest.mark.parametrize("command", SERIES_COMMANDS)
@pytest.mark.parametrize(
    "options",
    [
        {"dataset": IMGW_DAILY},
        {"version_path": "series/versions/imgw_hydro_daily/2024/2026-10-20_0123abcd"},
        {"dataset": "no.such.dataset"},
        # A raw root's archive version is no series version, though it is CMEMS's.
        {
            "version_path": "archives/versions/cmems_tide_gauge_hourly/2026-12-06_0123abcd"
        },
        {},
    ],
    ids=["imgw", "imgw_version", "unknown", "not_a_series_version", "none"],
)
def test_a_series_answer_of_no_cmems_dataset_is_no_use(command, options):
    assert served_use(command, options) is None


@pytest.fixture
def archive(raw):
    """The fixture tide gauge's stored month: (its version directory, the raw root)."""
    version = next((raw / "archives").rglob(DROGDEN)).parent
    return version, raw


@pytest.mark.parametrize("given", ["relative", "absolute", "main_file"])
def test_store_export_of_a_stored_cmems_version_is_a_files_use(archive, given):
    version, root = archive
    path = {
        "relative": version.relative_to(root).as_posix(),
        "absolute": str(version),
        "main_file": str(version / DROGDEN),
    }[given]

    assert served_use("store export", {"version_path": path, "root": root}) == (
        "files",
        "xx.cmems.monthly",
    )


def test_store_export_of_a_path_that_is_no_stored_version_is_no_use(archive):
    version, root = archive
    relative = version.relative_to(root).as_posix()

    # No root to resolve a relative path against, no such version, the root itself.
    assert served_use("store export", {"version_path": relative}) is None
    assert (
        served_use("store export", {"version_path": "archives/none", "root": root})
        is None
    )
    assert served_use("store export", {"version_path": str(root), "root": root}) is None
    assert served_use("store export", {}) is None


@pytest.mark.parametrize("command", ["analyses read", "analyses export"])
def test_analyses_of_a_cmems_station_are_an_analyses_use(command):
    assert served_use(command, {"station": "CMEMS-DrogdenCU"}) == ("analyses", ANALYSES)
    assert served_use(command, {"station": IMGW_HYDRO}) is None
    assert served_use(command, {}) is None


def test_another_command_is_no_use():
    assert served_use("datasets list", {"dataset": TIDE_GAUGE}) is None


# --------------------------------------------------------------------------
# Counts and their file
# --------------------------------------------------------------------------


def test_uses_are_counted_per_utc_day_and_written_in_date_and_key_order(tmp_path):
    path = tmp_path / USE_RECORDS_FILE
    records = UseRecords(
        path,
        clock=at(
            datetime(2026, 12, 6, 23, 59, 59, tzinfo=UTC),
            datetime(2026, 12, 7, 0, 0, tzinfo=UTC),
            datetime(2026, 12, 6, 12, 0, tzinfo=UTC),
            datetime(2026, 12, 7, 0, 0, 1, tzinfo=UTC),
            datetime(2026, 12, 6, 0, 0, tzinfo=UTC),
        ),
    )

    records.count(TIDE_GAUGE, "series")
    records.count(TIDE_GAUGE, "series")
    records.count(ANALYSES, "analyses")
    records.count("xx.cmems.monthly", "files")
    records.count(TIDE_GAUGE, "series")
    records.flush()

    assert lines(path) == [
        (
            '{"date":"2026-12-06","datasets":{'
            '"xx.cmems.analyses":{"series":0,"files":0,"analyses":1},'
            '"xx.cmems.tide_gauge_hourly":{"series":2,"files":0,"analyses":0}}}'
        ),
        (
            '{"date":"2026-12-07","datasets":{'
            '"xx.cmems.monthly":{"series":0,"files":1,"analyses":0},'
            '"xx.cmems.tide_gauge_hourly":{"series":1,"files":0,"analyses":0}}}'
        ),
    ]


def test_a_key_of_no_provider_keeping_records_is_not_counted(tmp_path):
    path = tmp_path / USE_RECORDS_FILE
    records = UseRecords(path, clock=at(datetime(2026, 12, 6, tzinfo=UTC)))

    records.count(IMGW_DAILY, "series")
    records.count("pl.imgw.analyses", "analyses")
    records.flush()

    assert not path.exists()


def test_nothing_is_written_without_counts_or_without_a_file(tmp_path):
    path = tmp_path / "obserwator" / USE_RECORDS_FILE
    UseRecords(path).flush()
    in_memory = UseRecords(None, clock=at(datetime(2026, 12, 6, tzinfo=UTC)))
    in_memory.count(TIDE_GAUGE, "series")
    in_memory.flush()

    assert not path.parent.exists()


@pytest.mark.skipif(os.name == "nt", reason="no permission bits on Windows")
def test_the_file_is_readable_by_its_owner_only(tmp_path):
    path = tmp_path / "obserwator" / USE_RECORDS_FILE
    records = UseRecords(path, clock=at(datetime(2026, 12, 6, tzinfo=UTC)))

    records.count(TIDE_GAUGE, "series")
    records.flush()

    assert path.stat().st_mode & 0o777 == 0o600


def test_a_later_flush_and_another_writer_add_to_the_same_days_line(tmp_path):
    path = tmp_path / USE_RECORDS_FILE
    path.write_text(
        '{"date":"2026-12-06","datasets":{'
        '"xx.cmems.mooring_hourly":{"series":1,"files":"x","analyses":-2},'
        '"xx.cmems.tide_gauge_hourly":{"series":5,"files":0,"analyses":0}}}\n'
        "half a line of a crash\n"
        '{"date":"2026-12-05","datasets":{'
        '"xx.cmems.monthly":{"series":0,"files":4,"analyses":0}}}\n',
        encoding="utf-8",
    )
    day = datetime(2026, 12, 6, 9, tzinfo=UTC)
    api = UseRecords(path, clock=at(day, day, day))
    gui = UseRecords(path, clock=at(day))

    api.count(TIDE_GAUGE, "series")
    api.flush()
    gui.count(ANALYSES, "analyses")
    gui.flush()
    api.count(TIDE_GAUGE, "series")
    api.count(TIDE_GAUGE, "series")
    api.flush()

    assert lines(path) == [
        (
            '{"date":"2026-12-05","datasets":{'
            '"xx.cmems.monthly":{"series":0,"files":4,"analyses":0}}}'
        ),
        (
            '{"date":"2026-12-06","datasets":{'
            '"xx.cmems.analyses":{"series":0,"files":0,"analyses":1},'
            '"xx.cmems.mooring_hourly":{"series":1,"files":0,"analyses":0},'
            '"xx.cmems.tide_gauge_hourly":{"series":8,"files":0,"analyses":0}}}'
        ),
    ]


@pytest.mark.skipif(
    os.name == "nt",
    reason="no permission bits on Windows: a read-only folder takes files",
)
def test_a_failed_write_keeps_the_counts_for_the_next_one(tmp_path, caplog):
    directory = tmp_path / "obserwator"
    directory.mkdir()
    path = directory / USE_RECORDS_FILE
    day = datetime(2026, 12, 6, 9, tzinfo=UTC)
    records = UseRecords(path, clock=at(day, day, day))
    records.count(TIDE_GAUGE, "series")
    records.count(TIDE_GAUGE, "series")
    directory.chmod(0o500)
    try:
        with caplog.at_level(logging.WARNING, logger="obserwator.use_records"):
            records.flush()
    finally:
        directory.chmod(0o700)
    assert not path.exists()
    assert len(caplog.records) == 1

    records.count(TIDE_GAUGE, "series")
    records.flush()

    assert lines(path) == [
        (
            '{"date":"2026-12-06","datasets":{'
            '"xx.cmems.tide_gauge_hourly":{"series":3,"files":0,"analyses":0}}}'
        )
    ]


# --------------------------------------------------------------------------
# The REST API's records
# --------------------------------------------------------------------------


def test_the_server_keeps_its_records_in_its_data_directory(tmp_path, monkeypatch):
    # Beside the roots of the same names' prefix, not in them.
    monkeypatch.setattr(settings, "root", tmp_path / "data_dir" / "obserwator-data")
    monkeypatch.setattr(settings, "raw_root", tmp_path / "data_dir" / "obserwator-raw")

    records = UseRecords.for_server()

    assert records.path == tmp_path / "data_dir" / "obserwator" / USE_RECORDS_FILE


@pytest.mark.parametrize(
    ("setting", "where"),
    [
        ("root", "obserwator"),
        ("root", "obserwator/data"),
        ("raw_root", "."),
        ("root", "link"),
    ],
    ids=["same", "inside", "holding", "through_a_link"],
)
def test_a_server_whose_directory_overlaps_a_root_keeps_its_records_in_memory(
    tmp_path, caplog, monkeypatch, setting, where
):
    data_dir = tmp_path / "data_dir"
    (data_dir / "obserwator").mkdir(parents=True)
    (tmp_path / "link").symlink_to(data_dir / "obserwator", target_is_directory=True)
    root = tmp_path / "link" if where == "link" else data_dir / where
    monkeypatch.setattr(settings, setting, root)

    with caplog.at_level(logging.WARNING, logger="obserwator.use_records"):
        records = UseRecords.for_server()

    assert records.path is None
    assert len(caplog.records) == 1


@pytest.fixture
def cmems_served(tmp_path, raw, monkeypatch):
    """A data root of the tide gauge's hourly series, served with CMEMS on."""
    config = tmp_path / "nogat.toml"
    config.write_text(
        '[obserwator.instance]\n[obserwator.instance.providers]\nCMEMS = "visible"\n',
        encoding="utf-8",
    )
    served_instance.cache_clear()
    data = tmp_path / "data"
    report = build_series(
        data,
        raw_root=raw,
        dataset=TIDE_GAUGE,
        start=date(2026, 11, 1),
        end=date(2026, 11, 30),
    )
    monkeypatch.setattr(settings, "root", data)
    monkeypatch.setattr(settings, "raw_root", raw)
    return report.version.parent.relative_to(data).as_posix()


def served_records(tmp_path):
    path = tmp_path / "data_dir" / "obserwator" / USE_RECORDS_FILE
    return [json.loads(line) for line in lines(path)] if path.exists() else []


def utc_today():
    return datetime.now(UTC).date().isoformat()


def test_each_served_cmems_series_is_counted_and_written_at_shutdown(
    tmp_path, cmems_served
):
    before = utc_today()
    with TestClient(app, headers={"User-Agent": "probe/1.0"}) as client:
        by_key = client.get(
            "/api/v1/series/read",
            params={"dataset": TIDE_GAUGE, "station": "CMEMS-Drogden", "limit": "1"},
        )
        by_version = client.get(
            "/api/v1/series/summary", params={"version_path": cmems_served}
        )
    after = utc_today()

    assert (by_key.status_code, by_version.status_code) == (200, 200)
    [line] = served_records(tmp_path)
    assert line["date"] in (before, after)
    # The day and the counts only: no address, no user agent, no option.
    assert line == {
        "date": line["date"],
        "datasets": {TIDE_GAUGE: {"series": 2, "files": 0, "analyses": 0}},
    }


def test_an_error_answer_of_a_cmems_series_is_not_counted(tmp_path, cmems_served):
    with TestClient(app) as client:
        answer = client.get(
            "/api/v1/series/read",
            params={"dataset": TIDE_GAUGE, "station": "CMEMS-Nowhere"},
        )

    assert answer.status_code == 400
    assert served_records(tmp_path) == []


def test_a_served_imgw_series_is_not_counted(tmp_path, fixture_root, monkeypatch):
    monkeypatch.setattr(settings, "root", fixture_root)
    with TestClient(app) as client:
        answer = client.get(
            "/api/v1/series/read",
            params={"dataset": IMGW_DAILY, "station": IMGW_HYDRO, "limit": "1"},
        )

    assert answer.status_code == 200
    assert served_records(tmp_path) == []


# --------------------------------------------------------------------------
# The GUI's records
# --------------------------------------------------------------------------


def test_the_gui_counts_an_answer_that_serves_data_not_a_304(tmp_path):
    config = GuiConfig(
        root=tmp_path / "data",
        gui_dir=tmp_path / "gui",
        request_limit=100_000,
        request_window=60,
        gui={},
        operator=None,
        instance=default_instance(),
        allowed_hosts=("testserver",),
    )
    gui = build_app(config)
    day = utc_today()

    with TestClient(gui):
        request = Request({"type": "http", "app": gui})
        for status in (200, 304, 200, 404):
            _used(request, Response(status_code=status), "series", TIDE_GAUGE, None)
        _used(request, Response(status_code=200), "analyses", ANALYSES, IMGW_DAILY)

    [line] = [json.loads(text) for text in lines(tmp_path / "gui" / USE_RECORDS_FILE)]
    assert line["date"] in (day, utc_today())
    assert line["datasets"] == {
        ANALYSES: {"series": 0, "files": 0, "analyses": 1},
        TIDE_GAUGE: {"series": 2, "files": 0, "analyses": 0},
    }


@pytest.fixture
def sea_gui(tmp_path):
    """The GUI's app on a data root of CMEMS's catalog and series, CMEMS served."""
    data = tmp_path / "sea-data"
    add_sea(data, tmp_path / "sea")
    config = GuiConfig(
        root=data,
        gui_dir=tmp_path / "gui",
        request_limit=100_000,
        request_window=60,
        gui={},
        operator=None,
        instance=parse_instance({"providers": {"CMEMS": "visible"}}, base=tmp_path),
        allowed_hosts=("testserver",),
    )
    return build_app(config)


def gui_records(tmp_path):
    path = tmp_path / "gui" / USE_RECORDS_FILE
    return [json.loads(text) for text in lines(path)] if path.exists() else []


def test_the_guis_series_view_is_a_series_use_and_its_files_are_files_uses(
    tmp_path, sea_gui
):
    series = f"/api/series/{TIDE_GAUGE}/{SEA_GAUGE}"
    file = f"/api/files/series/{TIDE_GAUGE}/{SEA_GAUGE}"
    table = {
        "table": f"data-{TIDE_GAUGE}-sea_level",
        "datasets": [TIDE_GAUGE],
        "columns": ["time", "sea_level [m]"],
        "rows": [["2026-11-01T00:00:00Z", 0.27]],
    }
    day = utc_today()

    with TestClient(sea_gui) as client:
        viewed = client.get(series, params={"start": "2026-11-01"})
        again = client.get(
            series,
            params={"start": "2026-11-01"},
            headers={"If-None-Match": viewed.headers["etag"]},
        )
        exported = client.get(file, params={"format": "json"})
        unchanged = client.get(
            file,
            params={"format": "json"},
            headers={"If-None-Match": exported.headers["etag"]},
        )
        tabled = client.post(
            f"/api/files/table/{SEA_GAUGE}",
            json=table,
            headers={
                "Sec-Fetch-Site": "same-origin",
                "Content-Type": "application/json",
            },
        )

    assert [
        answer.status_code for answer in (viewed, again, exported, unchanged, tabled)
    ] == [200, 304, 200, 304, 200]
    [line] = gui_records(tmp_path)
    assert line["date"] in (day, utc_today())
    # The two 304s count nothing
    assert line["datasets"] == {TIDE_GAUGE: {"series": 1, "files": 2, "analyses": 0}}


def test_the_guis_station_documents_and_stations_file_are_no_use(tmp_path, sea_gui):
    with TestClient(sea_gui) as client:
        answers = [
            client.get("/api/stations"),
            client.get(f"/api/stations/{SEA_GAUGE}"),
            client.get(f"/api/downloads/{SEA_GAUGE}"),
            client.get("/api/files/stations", params={"provider": "CMEMS"}),
            # A series the station has not: not_found, no use
            client.get(f"/api/series/{TIDE_GAUGE}/{SEA_METER}"),
        ]

    assert [answer.status_code for answer in answers] == [200, 200, 200, 200, 404]
    assert gui_records(tmp_path) == []
