"""
Example calls of the command catalog (AGI-2.2): a complete ``obserwator`` line and an excerpt of its result.

Every call is the canonical line of `obserwator.commands.format_command` (AGI-2.1):
`obserwator.commands.parse_command` reads it into a call that ``format_command``
writes as the same line, and its options pass `obserwator.commands.validate_command`.
A call whose result is a JSON document ends with ``--json`` (the CLI prints the
envelope, not the summary for a person); the call of a stream to stdout has no
``--json``, its data lines are the same either way.
Paths are absolute (``/data/obserwator-raw`` is the raw root and ``/data/obserwator``
the data root of the examples, ADR-017), so the line is the same in every working
directory and under every default root.

The result is an excerpt of the ``result`` of the ``obserwator-result/1`` envelope in
its JSON form: some fields of the result object; for a list command the list of
its first item with some fields; for a stream command the
start of the text, or the `obserwator.output.OutputReport` of a written file.
Store paths are relative to the command's root, as in every result
(``obserwator._jsonable``); a path in the other root (the raw sources of a build)
stays absolute.
`obserwator.commands.command_schema` publishes the examples in ``examples`` of each command.
"""

from collections.abc import Mapping
from typing import NamedTuple

__all__ = ["EXAMPLES", "Example"]


class Example(NamedTuple):
    """An example call: the canonical command line and an excerpt of its result."""

    call: str
    result: object


_ROOT = "/data/obserwator"
_RAW_ROOT = "/data/obserwator-raw"
_DAILY_VERSION = (
    "archives/versions/dane_hydrologiczne/dobowe/2024/codz_2024/"
    "2026-10-19_b6a19f65/codz_2024.zip"
)
_SERIES_VERSION = "series/versions/imgw_hydro_daily/2026-10-19_9a64f921/series.json"
_CELL_VERSION = "pmaxtp/versions/POT/751_317/2026-10-25_3f9c2a71/cell.json"
_PMAXTP = {"method": "POT", "latitude": 52.23, "longitude": 21.01}
_RABA_ITEM = {
    "kind": "hydro",
    "station_code": "149190310",
    "name": "Raba Górna",
    "river": "Raba",
    "provider": "IMGW",
}
_ANALYSES_VERSION = "analyses/versions/pl.imgw/2026-11-13_5d1e0a27/analyses.json"
_RABA_ANALYSIS = {
    "station_code": "149190310",
    "station": "149190310",
    "analysis": "flood_frequency.Q",
    "command": "series frequency",
    "status": "ok",
    "analyses_version": "2026-11-13_5d1e0a27",
    "program": {"name": "statystyk", "version": "1.0.0", "computation_version": 3},
}
_CATCHMENTS_VERSION = (
    "catchments/versions/imgw_catchments/2026-10-07_f002980a/catchments.json"
)
_STROZA_CATCHMENT = {
    "station_code": "149190310",
    "water_body": "Raba",
    "area_km2": 644.611,
    "upstream": [
        "149190340",
        "149190350",
        "149190370",
        "149200040",
        "149200060",
        "149200080",
    ],
    "release": "2.1.0",
    "area_method": "ellipsoidal",
}
_STROZA_GPKG = "/data/obserwator_catchment_149190310.gpkg"


def _page(item: Mapping[str, object], schema: str) -> list[dict[str, object]]:
    """The excerpt of a list result: its first item, led by the item's ``schema``."""
    return [{"schema": schema, **item}]


def _plan(item: Mapping[str, object], *, root: str = _RAW_ROOT) -> dict[str, object]:
    """The excerpt of an ``obserwator-plan/1`` plan of a root of the examples."""
    return {"schema": "obserwator-plan/1", "root": root, "items": [item]}


_DAILY_PLAN = _plan(
    {
        "dataset": "pl.imgw.hydro_daily",
        "server_path": "dane_hydrologiczne/dobowe/2024/codz_2024.zip",
        "status": "unchanged",
        "local_path": _DAILY_VERSION,
    }
)
_DAILY_SYNC = {
    "items": [
        {
            "slot": "archive:pl.imgw.hydro_daily:2024/codz_2024.zip",
            "status": "unchanged",
            "version": _DAILY_VERSION,
        }
    ],
    "cancelled": False,
}

EXAMPLES: Mapping[str, tuple[Example, ...]] = {
    "datasets list": (
        Example(
            "obserwator datasets list --kind hydro --json",
            _page(
                {
                    "key": "pl.imgw.hydro_daily",
                    "kind": "hydro",
                    "title": "Daily hydrological data",
                    "variables": {"H": "cm", "Q": "m3/s", "T": "degC"},
                    "first_year": 1951,
                    "provider": "IMGW",
                },
                "obserwator-dataset/1",
            ),
        ),
        Example(
            "obserwator datasets list --provider CHMU --json",
            _page(
                {
                    "key": "cz.chmu.hydro_daily",
                    "kind": "hydro",
                    "year_type": "calendar",
                    "first_year": 1887,
                    "provider": "CHMU",
                },
                "obserwator-dataset/1",
            ),
        ),
    ),
    "datasets files": (
        Example(
            "obserwator datasets files --dataset pl.imgw.hydro_daily --years 2022,2023 --json",
            _page(
                {
                    "dataset": "pl.imgw.hydro_daily",
                    "server_path": "dane_hydrologiczne/dobowe/2022/codz_2022_01.zip",
                    "year": 2022,
                    "month": 1,
                    "period_start": "2021-11-01",
                    "period_end": "2021-11-30",
                },
                "obserwator-archive-file/1",
            ),
        ),
        Example(
            "obserwator datasets files --dataset cz.chmu.hydro_daily --years 2024 "
            "--stations 0-203-1-900001 --json",
            _page(
                {
                    "dataset": "cz.chmu.hydro_daily",
                    "server_path": "hydrology/historical/data/daily/"
                    "H_0-203-1-900001_DQ_2024.json",
                    "year": 2024,
                    "station_code": "0-203-1-900001",
                },
                "obserwator-archive-file/1",
            ),
        ),
    ),
    "datasets download": (
        Example(
            "obserwator datasets download --dataset pl.imgw.hydro_daily --years 2024 "
            "--root /data/obserwator-raw --json",
            {
                "mode": "store",
                "root": _RAW_ROOT,
                "items": [
                    {
                        "slot": "archive:pl.imgw.hydro_daily:2024/codz_2024.zip",
                        "status": "new",
                        "path": _DAILY_VERSION,
                    }
                ],
                "cancelled": False,
            },
        ),
        Example(
            "obserwator datasets download --dataset pl.imgw.hydro_daily --years 2024 "
            "--root /data/obserwator-raw --check --json",
            _DAILY_PLAN,
        ),
        Example(
            "obserwator datasets download --dataset pl.imgw.meteo_synop_monthly "
            "--years 2023 --output-dir /data/pobrane --json",
            {
                "mode": "plain",
                "output_dir": "/data/pobrane",
                "files": [
                    {
                        "path": "/data/pobrane/dane_meteorologiczne/miesieczne/synop/"
                        "2023/2023_m_s.zip",
                        "status": "written",
                    }
                ],
            },
        ),
    ),
    "datasets providers": (
        Example(
            "obserwator datasets providers --json",
            _page(
                {
                    "id": "IMGW",
                    "country": "PL",
                    "key_prefix": "pl.imgw",
                    "license": {"id": "IMGW-PIB"},
                },
                "obserwator-provider/1",
            ),
        ),
    ),
    "variables list": (
        Example(
            "obserwator variables list --json",
            {
                "schema": "obserwator-variables/1",
                "variables": [
                    {
                        "id": "H",
                        "unit": "cm",
                        "ucum": "cm",
                        "standard_name": "water_surface_height_above_reference_datum",
                        "kinds": ["hydro"],
                        "definition": "Water level: the height of the water surface "
                        "above the gauge zero",
                        "providers": {
                            "IMGW": [
                                {"code": "COSTAN", "datasets": ["pl.imgw.hydro_daily"]}
                            ],
                            "CHMU": [
                                {"code": "HD", "datasets": ["cz.chmu.hydro_daily"]}
                            ],
                        },
                    }
                ],
            },
        ),
    ),
    "stations find": (
        Example(
            "obserwator stations find --kind hydro --query raba --json",
            _page(_RABA_ITEM, "obserwator-station/1"),
        ),
        Example(
            "obserwator stations find --kind hydro --query spindleruv --provider CHMU --json",
            _page(
                {
                    "kind": "hydro",
                    "station_code": "0-203-1-001000",
                    "name": "Špindlerův Mlýn",
                    "river": "Labe",
                    "provider": "CHMU",
                },
                "obserwator-station/1",
            ),
        ),
    ),
    "stations read": (
        Example(
            "obserwator stations read --root /data/obserwator --station 149190310 --json",
            {
                "schema": "obserwator-station-card/1",
                "code": "149190310",
                "provider": "IMGW",
                "first": "1951",
                "last": "2024",
                "subdaily": True,
            },
        ),
    ),
    "stations export": (
        Example(
            "obserwator stations export --root /data/obserwator --provider CHMU --kind hydro",
            '{"type":"FeatureCollection","schema":"obserwator-stations-export/1",',
        ),
        Example(
            "obserwator stations export --root /data/obserwator --format csv "
            "--output /data/stations.csv --json",
            {
                "output": "/data/stations.csv",
                "files": [{"path": "/data/stations.csv", "status": "written"}],
            },
        ),
    ),
    "current read": (
        Example(
            "obserwator current read --provider IMGW --kind hydro --station 149190310 "
            "--json",
            {
                "schema": "obserwator-current/1",
                "provider": "IMGW",
                "kind": "hydro",
                "rows": [
                    {
                        "provider": "IMGW",
                        "station_code": "149190310",
                        "station": "149190310",
                        "variable": "H",
                        "value": 162.0,
                        "unit": "cm",
                        "time": "2026-10-25T08:00:00Z",
                        "flag": "value",
                        "tier": "operational",
                    }
                ],
            },
        ),
        Example(
            "obserwator current read --provider CHMU --kind meteo "
            "--station 0-20000-0-11406 --variables Tair,P --json",
            {
                "schema": "obserwator-current/1",
                "provider": "CHMU",
                "kind": "meteo",
                "rows": [
                    {
                        "provider": "CHMU",
                        "station_code": "0-20000-0-11406",
                        "station": "0-20000-0-11406",
                        "variable": "Tair",
                        "value": -6.0,
                        "unit": "degC",
                        "time": "2026-12-06T09:50:00Z",
                        "flag": "value",
                        "tier": "operational",
                    },
                    {
                        "provider": "CHMU",
                        "station_code": "0-20000-0-11406",
                        "station": "0-20000-0-11406",
                        "variable": "P",
                        "value": 0.0,
                        "unit": "mm",
                        "time": "2026-12-06T09:50:00Z",
                        "flag": "value",
                        "tier": "operational",
                        "period": "PT10M",
                    },
                ],
            },
        ),
        Example(
            "obserwator current read --provider PIG --kind groundwater --check --json",
            {
                "schema": "obserwator-plan/1",
                "actions": [{"command": "current read", "status": "unverifiable"}],
            },
        ),
    ),
    "current hydro": (
        Example(
            "obserwator current hydro --station 149190310 --json",
            _page(
                {
                    "station_code": "149190310",
                    "station_name": "Raba Górna",
                    "river": "Raba",
                    "water_level_cm": 162.0,
                    "water_level_date": "2026-10-25 08:00:00",
                },
                "obserwator-hydro-current/1",
            ),
        ),
    ),
    "current meteo": (
        Example(
            "obserwator current meteo --json",
            _page(
                {
                    "station_code": "250180590",
                    "station_name": "Warszawa-Bielany",
                    "air_temp_degc": 8.4,
                    "air_temp_c": 8.4,
                    "air_temp_date": "2026-10-25 08:00:00",
                },
                "obserwator-meteo-current/1",
            ),
        ),
    ),
    "current synop": (
        Example(
            "obserwator current synop --station 12375 --json",
            _page(
                {
                    "station_code": "12375",
                    "station_name": "Warszawa",
                    "measurement_date": "2026-10-25",
                    "measurement_hour": 8,
                    "temperature_degc": 8.1,
                    "temperature_c": 8.1,
                    "pressure_hpa": 1016.2,
                },
                "obserwator-synop/1",
            ),
        ),
    ),
    "current warnings": (
        Example(
            "obserwator current warnings --kind meteo --json",
            _page(
                {
                    "kind": "meteo",
                    "event": "Silny wiatr",
                    "level": 1,
                    "valid_from": "2026-10-25T10:00:00Z",
                    "valid_to": "2026-10-25T20:00:00Z",
                },
                "obserwator-warning/1",
            ),
        ),
    ),
    "current hydro-states": (
        Example(
            "obserwator current hydro-states --main-only --json",
            _page(
                {
                    "station_code": "149190310",
                    "name": "Raba Górna",
                    "river": "Raba",
                    "water_state": "normal",
                },
                "obserwator-hydro-state/1",
            ),
        ),
    ),
    "current poll": (
        Example(
            "obserwator current poll --json",
            {
                "schema": "obserwator-poll-report/1",
                "answers": [
                    {
                        "dataset": "pl.imgw.hydro_current",
                        "url": "https://danepubliczne.imgw.pl/api/data/hydro",
                        "status": "captured",
                        "http_status": 200,
                    }
                ],
                "cancelled": False,
            },
        ),
        Example(
            "obserwator current poll --check --json",
            {
                "schema": "obserwator-plan/1",
                "actions": [{"command": "current poll", "status": "unverifiable"}],
            },
        ),
    ),
    "pmaxtp fetch": (
        Example(
            "obserwator pmaxtp fetch --latitude 52.23 --longitude 21.01 --json",
            {
                **_PMAXTP,
                "data": {"ks": {}, "sg": {}, "rb": {}},
                "edition": "1996-2025",
                "fetched_at": "2026-12-23T21:35:13Z",
            },
        ),
    ),
    "pmaxtp url": (
        Example(
            "obserwator pmaxtp url --latitude 52.23 --longitude 21.01 --json",
            {
                "schema": "obserwator-pmaxtp-url/1",
                "url": "https://powietrze.imgw.pl/tpmax-api-2026/point/P/KS/52.2300/21.0100",
            },
        ),
    ),
    "pmaxtp sync": (
        Example(
            "obserwator pmaxtp sync --root /data/obserwator-raw --latitude 52.23 --longitude 21.01 --json",
            {
                "status": "new",
                "version": _CELL_VERSION,
                "ind_x": 751,
                "ind_y": 317,
            },
        ),
        Example(
            "obserwator pmaxtp sync --root /data/obserwator-raw --latitude 52.23 --longitude 21.01 "
            "--check --json",
            {
                "schema": "obserwator-plan/1",
                "root": _RAW_ROOT,
                "actions": [{"command": "pmaxtp sync", "status": "unverifiable"}],
            },
        ),
    ),
    "pmaxtp read": (
        Example(
            "obserwator pmaxtp read --root /data/obserwator-raw --ind-x 751 --ind-y 317 --json",
            {**_PMAXTP, "edition": "1996-2025"},
        ),
    ),
    "store init": (
        Example(
            "obserwator store init --root /data/obserwator-raw --json",
            {"root": _RAW_ROOT, "schema": "obserwator-store/1"},
        ),
        Example(
            "obserwator store init --root /data/obserwator --kind data --json",
            {"root": _ROOT, "schema": "obserwator-data/1"},
        ),
    ),
    "store info": (
        Example(
            "obserwator store info --root /data/obserwator --json",
            {
                "schema": "obserwator-store-info/1",
                "root": _ROOT,
                "exists": True,
                "store_schema": "obserwator-data/1",
                "supported": True,
                "problems": [],
            },
        ),
    ),
    "store list": (
        Example(
            "obserwator store list --root /data/obserwator --kind problem --json",
            _page(
                {
                    "kind": "problem",
                    "version": _SERIES_VERSION,
                    "problem_code": "missing_sidecar",
                },
                "obserwator-store-entry/1",
            ),
        ),
    ),
    "store versions": (
        Example(
            "obserwator store versions --root /data/obserwator --kind series --json",
            _page(
                {
                    "slot": "series:pl.imgw.hydro_daily",
                    "kind": "series",
                    "dataset": "pl.imgw.hydro_daily",
                    "provider": "IMGW",
                    "file": "series.json",
                },
                "obserwator-current-version/1",
            ),
        ),
    ),
    "store sync": (
        Example(
            "obserwator store sync --root /data/obserwator-raw --datasets pl.imgw.hydro_daily "
            "--years 2024 --json",
            _DAILY_SYNC,
        ),
        Example(
            "obserwator store sync --root /data/obserwator-raw --datasets pl.imgw.hydro_daily "
            "--years 2024 --check --json",
            _DAILY_PLAN,
        ),
        Example(
            "obserwator store sync --root /data/obserwator-raw --plan /data/plan.json --json",
            _DAILY_SYNC,
        ),
    ),
    "stations build": (
        Example(
            "obserwator stations build --root /data/obserwator --raw-root /data/obserwator-raw --json",
            {
                "status": "new",
                "version": "stations/versions/imgw_stations/2026-10-25_da58e6b7/stations.geojson",
                "station_count": 1705,
                "without_location": 37,
            },
        ),
    ),
    "store import": (
        Example(
            "obserwator store import --root /data/obserwator --raw-root /data/obserwator-raw "
            "--provider-file /etc/nogat/siec.toml --json",
            {
                "provider": "SIEC",
                "items": [
                    {
                        "slot": "archive:pl.siec.hydro_daily:SIEC-01.csv",
                        "status": "new",
                        "version": f"{_RAW_ROOT}/archives/versions/files/siec/hydro_daily/"
                        "SIEC-01/2026-11-23_eade9206/SIEC-01.csv",
                    }
                ],
                "series": [
                    {
                        "status": "new",
                        "version": "series/versions/siec_hydro_daily/2026-11-23_6ac7729a/series.json",
                        "stations": 2,
                    }
                ],
                "catalog": {"status": "new", "station_count": 5},
                "cancelled": False,
            },
        ),
        Example(
            "obserwator store import --root /data/obserwator --raw-root /data/obserwator-raw "
            "--provider-file /etc/nogat/siec.toml --check --json",
            {
                "schema": "obserwator-plan/1",
                "root": _ROOT,
                "actions": [{"command": "store import", "status": "missing"}],
            },
        ),
    ),
    "store export": (
        Example(
            f"obserwator store export --version-path /data/obserwator-raw/{_DAILY_VERSION} --root /data/obserwator-raw "
            "--format jsonl --output /data/codz_2024.jsonl --json",
            {
                "output": "/data/codz_2024.jsonl",
                "files": [{"path": "/data/codz_2024.jsonl", "status": "written"}],
            },
        ),
    ),
    "series build": (
        Example(
            "obserwator series build --root /data/obserwator --raw-root /data/obserwator-raw "
            "--dataset pl.imgw.hydro_daily --json",
            {
                "status": "new",
                "version": _SERIES_VERSION,
                "stations": 2,
                "source_files": [f"{_RAW_ROOT}/{_DAILY_VERSION}"],
            },
        ),
        Example(
            "obserwator series build --root /data/obserwator --raw-root /data/obserwator-raw "
            "--dataset pl.imgw.hydro_daily --check --json",
            {
                "schema": "obserwator-plan/1",
                "root": _ROOT,
                "series_state": {"imgw_hydro_daily": "current"},
                "actions": [{"command": "series build", "status": "current"}],
            },
        ),
    ),
    "series select": (
        Example(
            "obserwator series select --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--stations 149190310 --variables H,Q --years 2020,2021,2022,2023 --json",
            {
                "dataset": "pl.imgw.hydro_daily",
                "version": _SERIES_VERSION,
                "stations": ["149190310"],
                "variables": ["H", "Q"],
                "years": [2020, 2021, 2022, 2023],
                "year_type": "hydrological",
            },
        ),
    ),
    "series read": (
        Example(
            "obserwator series read --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--station 149190310 --start 2024-01-01 --end 2024-01-31 --limit 10 --json",
            _page(
                {
                    "station_code": "149190310",
                    "date": "2024-01-01",
                    "hydro_year": 2024,
                    "measurements": {"H": {"value": 158.0, "flag": "value"}},
                },
                "obserwator-record/1",
            ),
        ),
    ),
    "profiles read": (
        Example(
            "obserwator profiles read --root /data/obserwator --dataset "
            "eu.cmems.mooring_profiles --station CMEMS-DrogdenCU --variables salinity "
            "--start 2026-11-01 --end 2026-11-01 --json",
            {
                "schema": "obserwator-profile/1",
                "dataset": "eu.cmems.mooring_profiles",
                "station_code": "CMEMS-DrogdenCU",
                "station": "CMEMS-DrogdenCU",
                "variables": {"salinity": "PSU"},
                "months": ["2026-11"],
                "rows": [
                    {
                        "time": "2026-11-01T00:00:00Z",
                        "depth": 1.0,
                        "variable": "salinity",
                        "value": 9.4,
                        "flag": "value",
                        "qc": 1,
                    }
                ],
                "attribution": [
                    "Generated using E.U. Copernicus Marine Service Information; "
                    "https://doi.org/10.48670/moi-00032"
                ],
                "terms_notice": [],
            },
        ),
    ),
    "series summary": (
        Example(
            "obserwator series summary --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--stations 149190310 --json",
            _page(
                {
                    "station_code": "149190310",
                    "variable": "H",
                    "unit": "cm",
                    "first": "2023-12-01",
                    "last": "2024-02-29",
                    "gaps": [["2023-12-02", "2023-12-31"]],
                },
                "obserwator-coverage/1",
            ),
        ),
    ),
    "series export": (
        Example(
            "obserwator series export --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--station 149190310 --format csv --output /data/raba.csv --json",
            {
                "output": "/data/raba.csv",
                "files": [{"path": "/data/raba.csv", "status": "written"}],
            },
        ),
        Example(
            "obserwator series export --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--station 149190310 --format json",
            '{"schema":"obserwator-series-export/1","dataset":"pl.imgw.hydro_daily",',
        ),
        Example(
            "obserwator series export --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--station 149190310 --format parquet --output /data/raba.parquet --json",
            {
                "output": "/data/raba.parquet",
                "files": [{"path": "/data/raba.parquet", "status": "written"}],
            },
        ),
    ),
    "series hec": (
        Example(
            "obserwator series hec --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--station 149190310 --variables H,Q --program ras --json",
            {
                "schema": "obserwator-hec/1",
                "program": "ras",
                "form": "table",
                "hec_type": "PER-AVER",
                "interval": "1DAY",
                "start_date": "01Sep2024",
                "start_time": "2400",
                "count": 2,
                "stage": "elevation",
                "table": "283.127\t3.25\r\n283.137\t3.5",
            },
        ),
        Example(
            "obserwator series hec --root /data/obserwator --dataset pl.imgw.hydro_daily "
            "--station 149190310 --variables H,Q --program ras --form dss "
            "--output /data/raba_hec.zip --json",
            {
                "form": "dss",
                "output": "/data/raba_hec.zip",
                "files": [{"path": "/data/raba_hec.zip", "status": "written"}],
            },
        ),
    ),
    "series columns": (
        Example(
            "obserwator series columns --dataset cz.chmu.meteo_daily --variables P "
            "--year-type both --json",
            {
                "schema": "obserwator-columns/1",
                "dataset": "cz.chmu.meteo_daily",
                "columns": [
                    {
                        "name": "hydro_year",
                        "meaning": "The hydrological year: 1 November to 31 October, "
                        "named after the year it ends in",
                        "unit": None,
                        "values": None,
                    }
                ],
                "parts": None,
            },
        ),
        Example(
            "obserwator series columns --dataset pl.imgw.hydro_daily --program ras "
            "--form dss --json",
            {
                "columns": [{"name": "STAGE", "unit": "m"}],
                "parts": [{"name": "A", "meaning": "The river"}],
            },
        ),
    ),
    "series subdaily": (
        Example(
            "obserwator series subdaily --root /data/obserwator "
            "--station 0-203-1-900001 --start 2026-12-01 --json",
            {
                "schema": "obserwator-subdaily/1",
                "station_code": "0-203-1-900001",
                "station": "0-203-1-900001",
                "dataset": "cz.chmu.hydro_subdaily",
                "units": {"H": "cm", "Q": "m3/s", "T": "degC"},
                "live": {"dataset": "cz.chmu.hydro_current", "tier": "operational"},
            },
        ),
    ),
    "series handoff": (
        Example(
            "obserwator series handoff --root /data/obserwator --station 149190310 "
            "--years 1991-2020 --json",
            {
                "schema": "nogat-handoff/1",
                "payload": {
                    "schema": "hydrolog-series/1",
                    "variable": "Q",
                    "unit": "m3/s",
                    "step": "day",
                },
            },
        ),
        Example(
            "obserwator series handoff --root /data/obserwator --station 149190310 "
            "--resolution annual --json",
            {
                "schema": "nogat-handoff/1",
                "payload": {"step": "year", "statistic": "max"},
                "result": {"analysis": "flood_frequency.Q"},
            },
        ),
    ),
    "analyses build": (
        Example(
            "obserwator analyses build --root /data/obserwator --json",
            {
                "status": "new",
                "programs": [
                    {"name": "hydrolog", "status": "ok", "version": "1.0.0"},
                    {"name": "statystyk", "status": "ok", "version": "1.0.0"},
                ],
                "providers": [
                    {
                        "provider": "IMGW",
                        "status": "new",
                        "version": _ANALYSES_VERSION,
                        "stations": 2,
                        "computed": 2,
                        "carried": 0,
                    }
                ],
            },
        ),
        Example(
            "obserwator analyses build --root /data/obserwator "
            "--analyses flood_frequency.Q --json",
            {
                "status": "new",
                "providers": [
                    {
                        "provider": "IMGW",
                        "status": "new",
                        "computed": 2,
                        "carried": 1,
                        "results_computed": 2,
                        "results_carried": 203,
                    }
                ],
            },
        ),
        Example(
            "obserwator analyses build --root /data/obserwator --check --json",
            {
                "schema": "obserwator-plan/1",
                "root": _ROOT,
                "actions": [{"command": "analyses build", "status": "newer"}],
            },
        ),
    ),
    "analyses list": (
        Example(
            "obserwator analyses list --root /data/obserwator --station 149190310 --json",
            _page(_RABA_ANALYSIS, "obserwator-analysis-summary/1"),
        ),
    ),
    "analyses read": (
        Example(
            "obserwator analyses read --root /data/obserwator --station 149190310 "
            "--analysis flood_frequency.Q --json",
            {
                **_RABA_ANALYSIS,
                "envelope": {
                    "schema": "statystyk-result/1",
                    "result": {"schema": "statystyk-series-frequency/1"},
                },
            },
        ),
    ),
    "analyses compute": (
        Example(
            "obserwator analyses compute --root /data/obserwator --station 149190310 "
            "--analysis flood_frequency.Q "
            "--options 'first_year=1991;return_periods=10,100' --json",
            {
                "schema": "obserwator-analysis/1",
                "station_code": "149190310",
                "station": "149190310",
                "analysis": "flood_frequency.Q",
                "options": {"first_year": 1991, "return_periods": [10, 100]},
                "stored": False,
                "status": "ok",
            },
        ),
    ),
    "analyses export": (
        Example(
            "obserwator analyses export --root /data/obserwator --station 149190310 "
            "--format csv --output /data/raba-analyses.csv --json",
            {
                "output": "/data/raba-analyses.csv",
                "files": [{"path": "/data/raba-analyses.csv", "status": "written"}],
            },
        ),
    ),
    "catchments build": (
        Example(
            "obserwator catchments build --root /data/obserwator "
            "--kartograf-root /data/kartograf --json",
            {
                "status": "new",
                "version": _CATCHMENTS_VERSION,
                "release": "2.1.0",
                "catchments": 869,
                "gauges": 869,
                "repaired": ["151230030", "152210030", "154169997"],
                "upstream_pairs": 11597,
            },
        ),
        Example(
            "obserwator catchments build --root /data/obserwator --check --json",
            {
                "schema": "obserwator-plan/1",
                "root": _ROOT,
                "actions": [{"command": "catchments build", "status": "current"}],
            },
        ),
    ),
    "catchments list": (
        Example(
            "obserwator catchments list --root /data/obserwator --stations 149190310 "
            "--json",
            _page(_STROZA_CATCHMENT, "obserwator-catchment-summary/1"),
        ),
    ),
    "catchments read": (
        Example(
            "obserwator catchments read --root /data/obserwator --station 149180100 --json",
            {
                "schema": "obserwator-catchment/1",
                "station_code": "149180100",
                "station": "149180100",
                "held": True,
                "area_km2": 498.847,
                "area_method": "ellipsoidal",
            },
        ),
    ),
    "catchments export": (
        Example(
            "obserwator catchments export --root /data/obserwator --station 149190310",
            '{"type":"FeatureCollection","schema":"obserwator-catchments-export/1",',
        ),
        Example(
            "obserwator catchments export --root /data/obserwator --station 149190310 "
            f"--format gpkg --output {_STROZA_GPKG} --json",
            {
                "output": _STROZA_GPKG,
                "files": [{"path": _STROZA_GPKG, "status": "written"}],
            },
        ),
    ),
    "instance area": (
        Example(
            "obserwator instance area --json",
            {
                "schema": "obserwator-instance-area/1",
                "type": "Feature",
                "properties": {"mode": "focus"},
            },
        ),
    ),
    "commands list": (
        Example(
            "obserwator commands list --json",
            {
                "schema": "obserwator-command-list/1",
                "tool": "obserwator",
                "lang": "en",
                "commands": [
                    {
                        "name": "datasets list",
                        "operation_id": "obserwator_datasets_list",
                        "group": "datasets",
                        "read_only": True,
                    }
                ],
            },
        ),
    ),
    "commands schema": (
        Example(
            "obserwator commands schema --command 'store sync' --json",
            {
                "schema": "obserwator-commands/1",
                "tool": "obserwator",
                "commands": [
                    {
                        "name": "store sync",
                        "operation_id": "obserwator_store_sync",
                        "check": "store sync",
                    }
                ],
            },
        ),
    ),
    "commands guide": (
        Example(
            "obserwator commands guide",
            "# Obserwator — guide for agents",
        ),
        Example(
            "obserwator commands guide --format llms --output /data/llms.txt --json",
            {
                "output": "/data/llms.txt",
                "files": [{"path": "/data/llms.txt", "status": "written"}],
            },
        ),
    ),
}
