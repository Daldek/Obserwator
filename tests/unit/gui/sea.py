"""
Copernicus Marine's sea platforms in a GUI test root (ADR-047), offline.

`add_sea` stores the fixture files of ``tests/fixtures/cmems``
(`tests.unit.test_parsing_cmems` describes them) in a raw root of its own, as a store
sync writes them, and builds into a data root CMEMS's catalog of the eight fixed
platforms of the list, the tide gauge `DROGDEN`'s hourly series (its November 2026 and
its ``history/`` record, moved to 2019-12-30 to 2020-01-01: the months 2019-12 and
2026-11) and the mooring `METER`'s profiles of November 2026 (temperature at four
depths, salinity at three, currents at eight on 2026-11-02 from 03:00 to 09:00 UTC).
The other platforms (`NO_DATA` among them) have neither series nor profiles.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

DROGDEN = "CMEMS-Drogden"
"""DMI's tide gauge at Drogden (type ``TG``): sea level, hourly."""
METER = "CMEMS-DrogdenCU"
"""GEOMETOC's current meter at Drogden (type ``MO``): profiles of 2026-11-02."""
NO_DATA = "CMEMS-Flaksvatn"
"""A river-flow station of the list (type ``RF``) without any series or profiles."""
TIDE_GAUGE = "xx.cmems.tide_gauge_hourly"
MOORINGS = "xx.cmems.mooring_profiles"
SEA_INSTANCE = """[obserwator.instance]
[obserwator.instance.providers]
CMEMS = "visible"
"""
"""An instance that serves every provider served by default and Copernicus Marine."""


def add_sea(root: Path, work: Path) -> None:
    """
    Build CMEMS's catalog, tide gauge series and mooring profiles into ``root``.

    Parameters
    ----------
    root : Path
        A writable data root (a copy of the fixture root, or a new one).
    work : Path
        An empty directory for the raw root and the moved record.
    """
    from obserwator.providers.xx.cmems import ADAPTER
    from obserwator.store import build_catalog, build_series, init_store
    from tests.unit.test_parsing_cmems import DROGDEN as GAUGE_FILE
    from tests.unit.test_parsing_cmems import (
        DROGDEN_CU,
        PLATFORMS,
        fixture,
        record_file,
    )
    from tests.unit.test_provider_cmems import HISTORY, LIST, MONTHLY, archive_of, store

    raw = init_store(work / "raw").root
    listed = ADAPTER.station_file(LIST, "index_platform.txt")
    assert listed is not None
    store(raw, listed, fixture(PLATFORMS))
    store(raw, archive_of(MONTHLY, f"TG/202611/{GAUGE_FILE}"), fixture(GAUGE_FILE))
    store(raw, archive_of(MONTHLY, f"MO/202611/{DROGDEN_CU}"), fixture(DROGDEN_CU))
    store(
        raw,
        archive_of(HISTORY, "TG/BO_TS_TG_Drogden.nc"),
        record_file(work / "BO_TS_TG_Drogden.nc"),
        extra={"cmems": {"period": ["2019-12-30", "2020-01-01"]}},
    )
    build_catalog(root, raw_root=raw, provider="CMEMS")
    for dataset, start, end in (
        (TIDE_GAUGE, date(2019, 12, 1), date(2019, 12, 31)),
        (TIDE_GAUGE, date(2026, 11, 1), date(2026, 11, 30)),
        (MOORINGS, date(2026, 11, 1), date(2026, 11, 30)),
    ):
        report = build_series(root, raw_root=raw, dataset=dataset, start=start, end=end)
        assert report.status == "new", (dataset, start, report.status)
