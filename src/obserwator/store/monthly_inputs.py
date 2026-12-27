"""
The hourly series and the profiles that analyses read, month by month (ADR-077).

A dataset of a version per calendar month (`obserwator.datasets.monthly_series`,
`obserwator.datasets.builds_profiles`) gives an analysis every month that has ended: the
running one changes every day, and with it every result would. `ended_months` names their
current versions with what each holds of a station; `export_hours` and `export_profile`
write a station's file of them for a program: the CSV of ``series export`` with the
variables an analysis reads and no flags, and ``obserwator-profile/1`` with the records
that have a value. They read a month at a time, column by column: a station's record of
sixty years is half a million hours.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from obserwator.datasets import (
    DatasetDescriptor,
    builds_profiles,
    get_dataset,
    monthly_series,
)
from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.store.export import _ATTRIBUTION_COLUMNS
from obserwator.store.profiles import PROFILE_SCHEMA, month_versions
from obserwator.store.reader import _relative, read_series_index, series_months
from obserwator.store.series import _pyarrow, _version_lines

__all__ = [
    "HeldStation",
    "MonthVersion",
    "ended_months",
    "export_hours",
    "export_profile",
    "held_by_month",
]


@dataclass(frozen=True)
class HeldStation:
    """What a version holds of a station: the SHA-256 of its file, its variables with a value."""

    sha256: str
    variables: frozenset[str]


@dataclass(frozen=True)
class MonthVersion:
    """The current version of a month: its index file, its directory, its stations."""

    month: str
    path: Path
    version: str
    sha256: str
    stations: Mapping[str, HeldStation]


def held_by_month(descriptor: DatasetDescriptor) -> bool:
    """Whether a dataset of the data root has a version per calendar month."""
    return monthly_series(descriptor) or builds_profiles(descriptor)


def ended_months(
    root: Path, key: str, *, today: date | None = None
) -> tuple[MonthVersion, ...]:
    """
    The current version of every month of a dataset that has ended, in month order.

    Parameters
    ----------
    root : pathlib.Path
        The data root.
    key : str
        A dataset of a version per month (`held_by_month`).
    today : datetime.date or None, optional
        The day whose month still runs; the present day (UTC) by default.
    """
    descriptor = get_dataset(key)
    last = (today or datetime.now(UTC).date()).replace(day=1) - timedelta(days=1)
    found = (
        _profile_months(root, descriptor, last)
        if builds_profiles(descriptor)
        else _series_months(root, descriptor, last)
    )
    return tuple(found)


def _series_months(
    root: Path, descriptor: DatasetDescriptor, last: date
) -> Iterator[MonthVersion]:
    for entry in series_months(root, dataset=descriptor.key, end=last):
        if entry.version is None or entry.meta is None:
            continue
        index = read_series_index(entry.version)
        yield MonthVersion(
            str(index.month),
            entry.version,
            _relative(root, entry.version.parent),
            entry.meta.sha256,
            {
                code: HeldStation(
                    station.sha256,
                    frozenset(
                        name
                        for name, coverage in station.variables.items()
                        if coverage.with_value > 0
                    ),
                )
                for code, station in index.stations.items()
            },
        )


def _profile_months(
    root: Path, descriptor: DatasetDescriptor, last: date
) -> Iterator[MonthVersion]:
    for month, path, sha256, document in month_versions(root, descriptor, last=last):
        yield MonthVersion(
            month,
            path,
            _relative(root, path.parent),
            sha256,
            {
                code: HeldStation(
                    entry["sha256"],
                    frozenset(
                        name
                        for name, held in entry["variables"].items()
                        if held["values"] > 0
                    ),
                )
                for code, entry in document["stations"].items()
            },
        )


def _tables(
    months: Iterable[MonthVersion], station: str, columns: Sequence[str]
) -> Iterator[Any]:
    """The columns of a station's file in each month that has it, its bytes checked."""
    pa, pq = _pyarrow()
    for month in months:
        held = month.stations.get(station)
        if held is None:
            continue
        file = month.path.parent / "stations" / f"{station}.parquet"
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != held.sha256:
            raise ObserwatorDataError(
                message(
                    "series.checksum_does_not_match_sidecar",
                    relative=f"{month.version}/stations/{file.name}",
                )
            )
        source = pq.ParquetFile(pa.BufferReader(data))
        there = set(source.schema_arrow.names)
        yield source.read(columns=[name for name in columns if name in there])


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _timestamps(column: Any) -> Any:
    """UTC instants as ``YYYY-MM-DDTHH:MM:SSZ`` (without a time zone database)."""
    import pyarrow as pa
    import pyarrow.compute as pc

    text = column.cast(pa.timestamp("s")).cast(pa.string())
    return pc.binary_join_element_wise(pc.replace_substring(text, " ", "T"), "Z", "")


def export_hours(
    months: Sequence[MonthVersion],
    /,
    *,
    dataset: str,
    station: str,
    variables: Sequence[str],
    output: Path,
) -> str:
    """
    Write a station's hours of ``months`` as a CSV; its SHA-256.

    The columns are ``time`` and ``<V> [<unit>]`` of each of ``variables``, with the
    provider's lines, as in ``series export``; no flags, years or tiers.
    """
    import pyarrow as pa
    import pyarrow.csv as pa_csv

    descriptor = get_dataset(dataset)
    table = pa.concat_tables(
        _tables(months, station, ["time", *(f"{name}_value" for name in variables)]),
        promote_options="default",
    )
    columns = {"time": _timestamps(table["time"])}
    for name in variables:
        if f"{name}_value" in table.column_names:
            columns[f"{name} [{descriptor.variables[name]}]"] = table[f"{name}_value"]
    lines = _version_lines(descriptor, [month.path for month in months])
    for name, texts in zip(
        _ATTRIBUTION_COLUMNS, (lines.attribution, lines.terms_notice), strict=True
    ):
        first = list(texts[: table.num_rows])
        columns[name] = pa.array(
            first + [None] * (table.num_rows - len(first)), pa.string()
        )
    pa_csv.write_csv(pa.table(columns), output)
    return _digest(output)


def export_profile(
    months: Sequence[MonthVersion],
    /,
    *,
    dataset: str,
    station: str,
    variables: Sequence[str],
    output: Path,
) -> str:
    """
    Write a station's records of ``months`` with a value as ``obserwator-profile/1``; its SHA-256.

    The rows have ``time``, ``depth``, ``variable`` and ``value``, one line each.
    """
    import pyarrow as pa
    import pyarrow.compute as pc

    descriptor = get_dataset(dataset)
    lines = _version_lines(descriptor, [month.path for month in months])
    head = {
        "schema": PROFILE_SCHEMA,
        "dataset": descriptor.key,
        "provider": descriptor.provider,
        "station_code": station,
        "station": station,
        "variables": {name: descriptor.variables[name] for name in variables},
        "months": [month.month for month in months if station in month.stations],
        **lines.fields(),
    }
    wanted = pa.array(list(variables), pa.string())
    with output.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(head, ensure_ascii=False)[:-1] + ', "rows": [')
        mark = "\n"
        for table in _tables(months, station, ["time", "depth", "variable", "value"]):
            kept = table.filter(
                pc.and_(
                    pc.is_in(table["variable"], value_set=wanted),
                    pc.is_valid(table["value"]),
                )
            )
            for time, depth, name, value in zip(
                _timestamps(kept["time"]).to_pylist(),
                kept["depth"].to_pylist(),
                kept["variable"].to_pylist(),
                kept["value"].to_pylist(),
                strict=True,
            ):
                stream.write(
                    f'{mark}{{"time": "{time}", "depth": {depth!r}, '
                    f'"variable": "{name}", "value": {value!r}}}'
                )
                mark = ",\n"
        stream.write("\n]}\n")
    return _digest(output)
