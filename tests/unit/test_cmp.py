"""The conventions of the providers' data against pieces of their files (Nogat CMP-1.8).

``scripts/formula_specs.py`` declares each convention; its control case is
``tests/fixtures/control/<name>/case.json`` (further ones ``case_<what>.json``): a piece
of a provider's real file, where it comes from, the arguments of the function and the
result expected, worked out by hand from the provider's file and description. The
``expected`` value is the whole result, but for a mapping with ``records`` (some of the
records), ``head`` (the first ones), ``count`` (their number) or ``hours`` (some of the
hours, ``"absent"`` for an hour that is not there).
"""

import gzip
import importlib
import inspect
import io
import json
import re
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from obserwator import get_dataset
from obserwator._parsing import (
    common,
    fmi,
    gdanskiewody,
    hydro,
    meteo,
    pig,
    smhi,
    syke,
)
from obserwator._provider_errors import provider_errors
from obserwator.captures import Spooled
from obserwator.datasets import ArchiveFile, _source_address, get_provider
from obserwator.models import Measurement, NormalizedRecord
from obserwator.store import export, hec, series, subdaily
from obserwator.variables import source_codes
from scripts.formula_specs import DELEGATED, TIER_B
from scripts.generate_formulas import DOCUMENT, document
from scripts.nogat_formulas import convert

CONTROL = Path(__file__).resolve().parents[1] / "fixtures" / "control"
CASES = sorted(CONTROL.glob("*/case*.json"))
SPECS = {spec.name: spec for spec in TIER_B}
_PARTS = re.compile(r"Day: .+; Gaps: .+; Sums: .+; Order: .+")


# --- a case's arguments and results as JSON -------------------------------------------


def _decoded(value: Any, folder: Path) -> Any:
    """An argument: bytes of a file, as they are or packed, its JSON, a date, a value."""
    if isinstance(value, list):
        return [_decoded(item, folder) for item in value]
    if not isinstance(value, dict) or len(value) != 1:
        return value
    ((kind, content),) = value.items()
    if kind == "file":
        return (folder / content).read_bytes()
    if kind == "gzip":
        return gzip.compress((folder / content).read_bytes())
    if kind == "json":
        return json.loads((folder / content).read_text(encoding="utf-8"))
    if kind == "date":
        return date.fromisoformat(content)
    if kind == "zip":
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w") as archive:
            for member, name in content.items():
                archive.writestr(member, (folder / name).read_bytes())
        return target.getvalue()
    return value


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _measurement(item: Measurement) -> list[Any]:
    found = [item.value, item.flag, item.quality, item.source_flag]
    return found if found[2:] != [None, None] else found[:2]


def _record(item: NormalizedRecord) -> dict[str, Any]:
    found: dict[str, Any] = {
        "station": item.station_code,
        "date": item.date.isoformat(),
        "hydro_year": item.hydro_year,
    }
    if item.period is not None:
        found["period"] = item.period
    for name, value in item.measurements.items():
        found[name] = _measurement(value)
        if name in item.extrema_dates:
            days = [day and day.isoformat() for day in item.extrema_dates[name]]
            exact = item.extrema_precision or {}
            found[f"{name}_when"] = [
                *days,
                item.extrema_occurrences[name],
                *exact.get(name, (None, None)),
            ]
    return found


def _plain(value: Any) -> Any:
    if isinstance(value, NormalizedRecord):
        return _record(value)
    if isinstance(value, datetime):
        return _stamp(value)
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple | Iterator):
        return [_plain(item) for item in value]
    return value


# --- how the functions that take the program's own types are called -----------------


def _tier_and_reading(
    dataset: str, month: str
) -> tuple[subdaily._Month, subdaily._Tier, subdaily._Reading]:
    descriptor = get_dataset(dataset)
    provider = get_provider(descriptor.provider)
    span = subdaily._Month(date.fromisoformat(f"{month}-01"))
    reading = subdaily._Reading(
        span,
        re.compile(provider.station_code_pattern),
        _source_address(descriptor),
        ("H", "Q", "T"),
    )
    return span, subdaily._Tier(span.hours, {}), reading


def _hours(span: subdaily._Month, tier: subdaily._Tier) -> dict[str, float]:
    """The values of a tier by station, variable and hour."""
    return {
        f"{station} {variable} {span.stamp(hour)}": values[hour]
        for (station, variable), (values, states) in tier.series.items()
        for hour in range(span.hours)
        if states[hour] == subdaily._VALUE
    }


def _file_hours(read: Any, arguments: dict[str, Any]) -> dict[str, float]:
    span, tier, reading = _tier_and_reading(arguments["dataset"], arguments["month"])
    archive = _archive(arguments["dataset"], "x", station=arguments.get("station"))
    assert read(
        series._Input(archive, _version("x", None, None)),
        arguments["data"],
        reading,
        tier,
    )
    return _hours(span, tier)


def _spooled(answer: Mapping[str, Any]) -> Spooled:
    return Spooled(
        time=answer["time"],
        address=answer["address"],
        status=answer["status"],
        sha256="",
        content=answer["body"].encode(),
    )


def _operational(dataset: str, month: str, answer: Mapping[str, Any]) -> Any:
    span, tier, reading = _tier_and_reading(dataset, month)
    assert subdaily._hydro_back(_spooled(answer), reading, tier)
    return _hours(span, tier)


def _merged(month: str, telemetry: bytes, answer: Mapping[str, Any]) -> Any:
    """The value and the tier of each hour of a month of two inputs."""
    descriptor = get_dataset("pl.imgw.hydro_subdaily")
    span, archive, reading = _tier_and_reading("pl.imgw.hydro_telemetry", month)
    subdaily._telemetry(
        series._Input(
            _archive("pl.imgw.hydro_telemetry", "x"), _version("x", None, None)
        ),
        telemetry,
        reading,
        archive,
    )
    _, operational, reading = _tier_and_reading("pl.imgw.hydro_operational", month)
    subdaily._hydro_back(_spooled(answer), reading, operational)
    ranks = [
        subdaily._TIERS.index(get_dataset(key).tier) for key in descriptor.inputs or ()
    ]
    assert ranks == sorted(ranks)
    read = subdaily._MonthInputs(tiers=[archive, operational])
    merged = subdaily._merge(read, ranks, span.hours)
    return {
        f"{station} {variable} {span.stamp(hour)}": [
            values[hour],
            subdaily._TIERS[tiers[hour]],
        ]
        for station, columns in merged.stations.items()
        for variable, (values, tiers) in columns.items()
        for hour in range(span.hours)
        if tiers[hour] < len(subdaily._TIERS)
    }


def _archive(dataset: str, path: str, *, station: str | None = None) -> ArchiveFile:
    year = re.search(r"/(\d{4})_[^/]*$", path)
    number = int(year[1]) if year else None
    return ArchiveFile(
        dataset=dataset,
        server_path=path,
        url=path,
        year=number,
        month=None,
        param=None,
        year_type="calendar",
        period_start=number and date(number, 1, 1),  # type: ignore[arg-type]
        period_end=number and date(number, 12, 31),  # type: ignore[arg-type]
        station_code=station,
    )


def _version(
    relative: str, downloaded: str | None, modified: str | None
) -> series._Version:
    meta = {"downloaded_at": downloaded, "extra": {"http": {"last_modified": modified}}}
    return series._Version("", Path(relative), relative, meta)


def _versions(versions: Iterable[Mapping[str, Any]]) -> list[series._Version]:
    return [
        _version(item["relative"], item["downloaded_at"], item["last_modified"])
        for item in versions
    ]


def _first_inputs(versions: Iterable[Mapping[str, Any]]) -> list[str]:
    archive = _archive("pl.pig.groundwater_readings", "x")
    found = series._by_precedence(
        series._Input(archive, version) for version in _versions(versions)
    )
    return [item.version.relative for item in found]


def _current(versions: Iterable[Mapping[str, Any]]) -> str | None:
    found = series._pick_current(_versions(versions))
    return None if found is None else found.relative


def _synop(files: Iterable[str]) -> list[list[Any]]:
    inputs = [
        series._Input(
            _archive("pl.imgw.meteo_synop_daily", path), _version(path, None, None)
        )
        for path in files
    ]
    return [list(item) for item in sorted(series._superseded(inputs))]


def _smhi_days(
    values: bytes, api: smhi.Api, parameter: str, **arguments: str
) -> Iterator[NormalizedRecord]:
    return smhi.daily_records(
        smhi.read_values(values, filename="piece"),
        factor=smhi.FACTORS.get((api, parameter), 1.0),
        dataset=arguments["dataset"],
        station=arguments["station"],
        variable=arguments["variable"],
    )


def _fmi_days(
    days: bytes, fmisid: int, year: int, dataset: str, station: str
) -> Iterator[NormalizedRecord]:
    return fmi.daily_records(
        fmi.read_daily(days, fmisid=fmisid, year=year, filename="piece"),
        dataset=dataset,
        station=station,
        codes=source_codes("FMI", "fi.fmi.daily_archive"),
    )


def _syke_days(
    values: bytes,
    flags: bytes,
    quantity: syke.Quantity,
    year: int,
    dataset: str,
    station: str,
    variable: str,
) -> Iterator[NormalizedRecord]:
    return syke.daily_records(
        syke.read_year(values, quantity=quantity, year=year, filename="piece"),
        flags=syke.read_flags(flags, filename="Lippu"),
        dataset=dataset,
        station=station,
        variable=variable,
        filename="piece",
    )


def _pig_hours(fold: Any, found: bytes, filename: str) -> dict[str, float | None]:
    state = pig.AutoHours()
    fold(pig.pages(found, filename=filename), state, filename=filename)
    assert not state.unresolved
    return {
        f"{point} {_stamp(hour.replace(tzinfo=UTC))}": value
        for point, hours in state.values.items()
        for hour, (_, value) in hours.items()
    }


def _cmems_hours(**arguments: Any) -> dict[str, float | None]:
    from obserwator._parsing.cmems import read_month

    first, last = arguments["month"]
    content = read_month(
        arguments["data"],
        filename=arguments["filename"],
        month=(first, last),
        variables=arguments["variables"],
    )
    return {
        f"{series_.variable} {_stamp(hour)}": value
        for series_ in content.hours
        for hour, value in series_.points
    }


def _listed_errors(dataset: str, archive_name: str, data: bytes) -> list[str]:
    """The values of a piece the list of known errors names."""
    records = hydro.normalize_hydro_archive(dataset, archive_name, data)
    return [
        f"{record.station_code} {entry.variable} {record.date}"
        for record in records
        for entry in provider_errors(dataset)
        if entry.station == record.station_code
        and (item := record.measurements.get(entry.variable)) is not None
        and item.value is not None
        and entry.holds(record.date, item.value)
    ]


def _half_years(days: bytes, units: Mapping[str, str]) -> dict[str, Any]:
    """The table of the half-years of the daily discharge of twelve months' files."""
    daily: dict[date, Mapping[str, Measurement]] = {}
    with zipfile.ZipFile(io.BytesIO(days)) as months:
        for name in months.namelist():
            one = io.BytesIO()
            with zipfile.ZipFile(one, "w") as archive:
                archive.writestr(name, months.read(name))
            stem = name.removesuffix(".csv")
            for record in hydro.normalize_hydro_archive(
                "pl.imgw.hydro_daily", f"{stem}.zip", one.getvalue()
            ):
                daily[record.date] = record.measurements
    header, rows = export._half_year_table(daily, units)
    found = []
    for row in rows:
        cells = dict(zip(header, row, strict=True))
        item: dict[str, Any] = {key: cells[key] for key in ("date", "year", "period")}
        for statistic in ("min", "mean", "max"):
            value = cells[f"Q_{statistic} [m³/s]"]
            item[statistic] = float(value) if value else None
            if value and statistic != "mean":
                item[f"{statistic}_when"] = [
                    cells[f"Q_{statistic}_start"],
                    cells[f"Q_{statistic}_end"],
                    int(cells[f"Q_{statistic}_occurrences"]),
                ]
        found.append(item)
    return {"rows": found}


def _years(years: Iterable[int]) -> list[dict[str, Any]]:
    """The first and the last day of hydrological years, by month 1 and 12."""
    return [
        {
            "hydro_year": year,
            "start": common.hydro_to_calendar_date(year, 1, 1).isoformat(),
            "end": common.hydro_to_calendar_date(year, 12, 31).isoformat(),
        }
        for year in years
    ]


def _term_hours(**arguments: Any) -> dict[str, Any]:
    return {
        f"{station} {variable} {_stamp(datetime.fromisoformat(str(time)))}": (
            _measurement(value)  # type: ignore[arg-type]
        )
        for station, variable, points in meteo.synop_term_points(**arguments)
        for time, value in points
    }


CALLS: Mapping[str, Callable[..., Any]] = {
    "obserwator._parsing.meteo.synop_term_points": _term_hours,
    "obserwator.store.subdaily._telemetry": lambda **a: _file_hours(
        subdaily._telemetry, a
    ),
    "obserwator.store.subdaily._chmu_hourly": lambda **a: _file_hours(
        subdaily._chmu_hourly, a
    ),
    "obserwator.store.subdaily._hydro_back": _operational,
    "obserwator.store.subdaily._merge": _merged,
    "obserwator.store.series._pick_current": _current,
    "obserwator.store.series._by_precedence": _first_inputs,
    "obserwator.store.series._superseded": _synop,
    "obserwator.store.export._half_year_table": _half_years,
    "obserwator._provider_errors.provider_errors": _listed_errors,
    "obserwator._parsing.smhi.daily_records": _smhi_days,
    "obserwator._parsing.fmi.daily_records": _fmi_days,
    "obserwator._parsing.syke.daily_records": _syke_days,
    "obserwator._parsing.pig.auto_hours": lambda **a: _pig_hours(pig.auto_hours, **a),
    "obserwator._parsing.pig.logger_hours": lambda **a: _pig_hours(
        pig.logger_hours, **a
    ),
    "obserwator._parsing.cmems.read_month": _cmems_hours,
    "obserwator._parsing.gdanskiewody.hourly_points": lambda content, filename: {
        _stamp(hour): value
        for hour, value in gdanskiewody.hourly_points(content, filename=filename)
    },
    "obserwator._parsing.common.hydro_to_calendar_date": _years,
}


def _function(path: str) -> Callable[..., Any]:
    module, name = path.rsplit(".", 1)
    return getattr(importlib.import_module(module), name)  # type: ignore[no-any-return]


def _called(function: str, arguments: dict[str, Any]) -> Any:
    """The result of a case's function; positional-only arguments in their order."""
    if function in CALLS:
        return CALLS[function](**arguments)
    target = _function(function)
    names = [
        name
        for name, parameter in inspect.signature(target).parameters.items()
        if parameter.kind is parameter.POSITIONAL_ONLY
    ]
    positional = [arguments.pop(name) for name in names if name in arguments]
    return target(*positional, **arguments)


def _key(record: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(record.get(name) for name in ("station", "date", "period"))


def _compare(result: Any, expected: Any) -> None:
    parts = {"records", "head", "count", "hours"}
    if not isinstance(expected, dict) or not parts & set(expected):
        assert result == expected
        return
    if "count" in expected:
        assert len(result) == expected["count"]
    if "head" in expected:
        assert result[: len(expected["head"])] == expected["head"]
    if "records" in expected:
        found = {_key(record): record for record in result}
        for record in expected["records"]:
            actual = found[_key(record)]
            assert {name: actual.get(name) for name in record} == record
    for hour, value in expected.get("hours", {}).items():
        assert result.get(hour, "absent") == value, hour


# --- the tests -------------------------------------------------------------------------


def test_every_spec_has_a_case_and_every_case_a_spec() -> None:
    assert {path.parent.name for path in CASES if path.name == "case.json"} == set(
        SPECS
    )
    assert {path.name for path in CONTROL.iterdir()} == set(SPECS)


@pytest.mark.parametrize("spec", TIER_B, ids=lambda spec: spec.name)
def test_convention_has_its_four_parts(spec: Any) -> None:
    assert _PARTS.fullmatch(spec.convention)
    assert callable(_function(spec.function))


@pytest.mark.parametrize(
    "path", CASES, ids=lambda path: f"{path.parent.name}-{path.stem}"
)
def test_control_case(path: Path) -> None:
    case = json.loads(path.read_text(encoding="utf-8"))
    assert case["spec"] == path.parent.name
    assert case["function"] == SPECS[case["spec"]].function
    if case["spec"] == "cmems_hours":
        pytest.importorskip("netCDF4")
    arguments = {
        name: _decoded(value, path.parent) for name, value in case["arguments"].items()
    }
    _compare(_plain(_called(case["function"], arguments)), case["expected"])


@pytest.mark.parametrize(
    "module",
    [
        "obserwator._parsing.camels",
        "obserwator._parsing.chmu",
        "obserwator._parsing.files",
        "obserwator._parsing.fmi",
        "obserwator._parsing.gdanskiewody",
        "obserwator._parsing.pig",
        "obserwator._parsing.smhi",
        "obserwator._parsing.syke",
        "obserwator.store.series",
    ],
)
def test_hydrological_year_of_every_reader(module: str) -> None:
    path = CONTROL / "hydrological_year" / "hydrological_year.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    for case in cases["days"]:
        day = date.fromisoformat(case["date"])
        assert _function(f"{module}._hydro_year")(day) == case["hydro_year"]


def test_conversion_factors_are_those_of_the_units_table() -> None:
    """CMP-4.3: the factors the readers hold agree with Nogat's table of units."""
    assert {
        ("metobs", "8"): convert(1.0, "m", "cm"),
        ("metobs", "10"): convert(1.0, "s", "h"),
    } == smhi.FACTORS
    assert float(hec._CENTIMETRE) == convert(1.0, "cm", "m")
    constants = {
        constant.name: float(constant.value)
        for spec in TIER_B
        for constant in spec.constants
    }
    assert constants["seconds_per_day"] == convert(1.0, "d", "s")
    assert constants["centimetres_per_metre"] == convert(1.0, "m", "cm")
    assert constants["hours_per_second"] == convert(1.0, "s", "h")


def test_document_is_fresh() -> None:
    assert DOCUMENT.read_text(encoding="utf-8") == document(), (
        "run python -m scripts.generate_formulas"
    )


# --- the computations left to libraries (CMP-1.2) -------------------------------------


def test_every_delegated_computation_has_its_test() -> None:
    for row in DELEGATED:
        assert callable(globals()[row.test.partition("::")[2]])


def test_transform_smoke() -> None:
    pyproj = pytest.importorskip("pyproj")
    transformer = pyproj.Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)
    # PL-1992: the meridian 19 E at the false easting, the equator at the false northing.
    assert transformer.transform(500_000.0, -5_300_000.0) == pytest.approx(
        (19.0, 0.0), abs=1e-9
    )


def test_geodesic_area_smoke() -> None:
    pyproj = pytest.importorskip("pyproj")
    transformer = pyproj.Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)
    xs = [499_950.0, 500_050.0, 500_050.0, 499_950.0]
    ys = [500_000.0, 500_000.0, 500_100.0, 500_100.0]
    area, _ = pyproj.Geod(ellps="GRS80").polygon_area_perimeter(
        *transformer.transform(xs, ys)
    )
    # The scale of PL-1992 on its central meridian is 0.9993.
    assert area == pytest.approx(100.0**2 / 0.9993**2, rel=1e-6)


def test_coverage_smoke() -> None:
    shapely = pytest.importorskip("shapely")
    squares = [shapely.box(0, 0, 1.1, 1), shapely.box(1, 0, 2, 1)]
    left, right = shapely.get_parts(shapely.coverage_clean(squares))
    assert left.area + right.area == pytest.approx(2.0)
    assert left.intersection(right).length == pytest.approx(1.0)
    line = shapely.linestrings([(0, 0), (5, 1), (10, 0)])
    assert shapely.get_num_coordinates(shapely.simplify(line, 2.0)) == 2
    assert shapely.get_num_coordinates(shapely.simplify(line, 0.5)) == 3
