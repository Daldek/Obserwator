"""
CAMELS-PL's ZIP: the layout of a release, its daily series and its attributes (ADR-036).

A release is one ZIP (`obserwator._camels`). `layout` finds the members Obserwator reads
by their path pattern below any root folder and refuses a ZIP whose layout differs (a
member missing or found twice, the three series folders holding other gauges);
`check_headers` refuses a series file of another header and an attribute file whose
first column is no ``gauge_id``. Both raise ``data_error`` with ``details.reason``
``release_layout`` naming the release, before anything is written.

`series_records` gives the records of one of the three series of the data root, a
gauge's file at a time, each row one day with a value or ``missing`` for every
variable (an empty cell); `parse_camels_series` does it for one member file.
`read_attributes` gives the nine attribute files of every gauge, grouped by file, a
number where the cell is one and its text otherwise (``jja``, ``1955-11-01``), None for
an empty cell. Values are taken as published, a simulated negative discharge of the
LSTM included (model output, never corrected). The observed discharge, specific
discharge and water level, which CAMELS-PL took from IMGW-PIB and Obserwator holds from
IMGW-PIB itself, are read by no series (the plan's Design).
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from typing import IO
from zipfile import BadZipFile, ZipFile

from obserwator._camels import (
    ATTRIBUTE_FILES,
    RELEASES,
    SERIES_FILES,
    SERIES_HEADERS,
    SeriesKind,
)
from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import Message, message
from obserwator.models import Measurement, NormalizedRecord

__all__ = [
    "FORCING_EOBS",
    "FORCING_G2DC",
    "SERIES",
    "SIMULATIONS",
    "Layout",
    "check_headers",
    "layout",
    "layout_error",
    "parse_camels_series",
    "read_attributes",
    "series_records",
]

FORCING_EOBS = "pl.camels.forcing_eobs_daily"
"""The daily catchment means of E-OBS v33.0e (decision 8 of the plan)."""
FORCING_G2DC = "pl.camels.forcing_g2dc_daily"
"""The daily catchment means of G2DC-PL+ (to 2019)."""
SIMULATIONS = "pl.camels.simulations_daily"
"""The LSTM and HBV simulations and the PET of Hargreaves and of Penman–Monteith."""

SERIES: Mapping[str, tuple[SeriesKind, Mapping[str, str]]] = {
    FORCING_EOBS: (
        "eobs",
        {
            "P": "precipitation_mean",
            "P_min": "precipitation_min",
            "P_max": "precipitation_max",
            "P_sd": "precipitation_stdev",
            "Tmean": "temperature_mean",
            "Tmax": "maximum_temperature_mean",
            "Tmin": "minimum_temperature_mean",
            "wind_speed": "wind_speed_mean",
            "humidity": "relative_humidity_mean",
            "irradiance": "radiation_global_mean",
            "pressure_sea": "sea_level_air_pressure_mean",
        },
    ),
    FORCING_G2DC: (
        "g2dc",
        {
            "P": "precipitation_mean",
            "P_min": "precipitation_min",
            "P_max": "precipitation_max",
            "P_sd": "precipitation_stdev",
            "Tmax": "maximum_temperature_mean",
            "Tmin": "minimum_temperature_mean",
            "wind_speed": "wind_speed_mean",
            "humidity": "relative_humidity_mean",
        },
    ),
    # ``simulation_period`` labels the same calendar windows in every file (the data
    # description, 6.3: validation 2000-11-01 to 2005-10-31, training to 2015-12-31,
    # testing from 2016-01-01): the variable notes name them, no column repeats them.
    SIMULATIONS: (
        "simulations",
        {
            "q_lstm": "discharge_spec_sim_lstm",
            "Q_lstm": "discharge_vol_sim_lstm",
            "q_lstm_sd": "discharge_spec_sim_lstm_ensemble_std",
            "q_hbv": "discharge_spec_sim_hbv",
            "Q_hbv": "discharge_vol_sim_hbv",
            "q_hbv_sd": "discharge_spec_sim_hbv_ensemble_std",
            "PET_hargreaves": "pet_hargreaves",
            "PET_penman": "pet_penman",
        },
    ),
}
"""Of each series dataset: the folder it reads and the column of each of its variables."""

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_GAUGE = re.compile(r"[0-9]{9}")


@dataclass(frozen=True)
class Layout:
    """
    The members of a release's ZIP that Obserwator reads, found by their pattern.

    Attributes
    ----------
    series : Mapping of str to Mapping of str to str
        Of each series folder (``eobs``, ``g2dc``, ``simulations``) the member of
        each gauge, by its IMGW-PIB code.
    attributes : tuple of (str, str)
        The nine attribute files: their group in the catalog's ``camels`` object and
        their member, in the order of `obserwator._camels.ATTRIBUTE_FILES`.
    """

    series: Mapping[SeriesKind, Mapping[str, str]]
    attributes: tuple[tuple[str, str], ...]

    @property
    def gauges(self) -> tuple[str, ...]:
        """The gauges of the release, sorted: those of its series folders."""
        return tuple(sorted(self.series["eobs"]))


def layout_error(version: str, name: str, problem: Message) -> ObserwatorDataError:
    """
    The refusal of a release's ZIP whose layout or bytes differ (``release_layout``).

    Parameters
    ----------
    version : str
        The release the ZIP was asked as.
    name : str
        The ZIP's file name.
    problem : Message
        What differs (a ``camels.layout_*`` message).

    Returns
    -------
    ObserwatorDataError
        ``data_error`` with ``details.reason`` ``release_layout``, ``details.release``
        and ``details.file``, and the hint naming the supported releases.
    """
    supported = ", ".join(item.version for item in RELEASES)
    return ObserwatorDataError(
        message("camels.release_layout", version=version, name=name, problem=problem),
        details={"reason": "release_layout", "release": version, "file": name},
        hint=message("camels.release_layout_hint", supported=supported),
    )


def layout(names: Iterable[str], /, *, version: str, name: str) -> Layout:
    """
    Find the members a release's ZIP must hold, by their path pattern.

    Parameters
    ----------
    names : iterable of str
        The member names of the ZIP (its central directory).
    version : str
        The release the ZIP was asked as (named in a refusal).
    name : str
        The ZIP's file name (named in a refusal).

    Returns
    -------
    Layout
        The members of the three series folders and of the nine attribute files.

    Raises
    ------
    ObserwatorDataError
        ``release_layout``: an attribute file missing or found twice, a series
        folder empty or a gauge's file found twice, or the series folders holding
        other gauges.
    """
    members = [item for item in names if not item.endswith("/")]
    attributes: list[tuple[str, str]] = []
    for group, pattern in ATTRIBUTE_FILES:
        found = [item for item in members if pattern.search(item)]
        if len(found) != 1:
            problem = (
                message("camels.layout_member_missing", pattern=pattern.pattern)
                if not found
                else message(
                    "camels.layout_member_twice",
                    count=len(found),
                    pattern=pattern.pattern,
                )
            )
            raise layout_error(version, name, problem)
        attributes.append((group, found[0]))
    series: dict[SeriesKind, dict[str, str]] = {}
    for kind, pattern in SERIES_FILES.items():
        files: dict[str, str] = {}
        for item in members:
            matched = pattern.search(item)
            if matched is None:
                continue
            if matched[1] in files:
                raise layout_error(
                    version,
                    name,
                    message(
                        "camels.layout_member_twice", count=2, pattern=pattern.pattern
                    ),
                )
            files[matched[1]] = item
        if not files:
            raise layout_error(
                version,
                name,
                message("camels.layout_member_missing", pattern=pattern.pattern),
            )
        series[kind] = files
    kinds = list(series)
    for other in kinds[1:]:
        if set(series[other]) != set(series[kinds[0]]):
            raise layout_error(
                version,
                name,
                message("camels.layout_gauges", first=kinds[0], second=other),
            )
    return Layout(series, tuple(attributes))


def _text(archive: ZipFile, member: str) -> IO[str]:
    """A member as text: UTF-8 (a byte-order mark skipped), its line ends kept for csv."""
    return io.TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="")


def _header(archive: ZipFile, member: str) -> list[str]:
    """The first row of a member (none of an empty one)."""
    with _text(archive, member) as stream:
        return next(csv.reader(stream), [])


def check_headers(
    archive: ZipFile, found: Layout, /, *, version: str, name: str
) -> None:
    """
    Check the header of every member a release's series and catalog read.

    Parameters
    ----------
    archive : zipfile.ZipFile
        The release's ZIP.
    found : Layout
        Its members (`layout`).
    version, name : str
        The release and the ZIP's file name (named in a refusal).

    Raises
    ------
    ObserwatorDataError
        ``release_layout``: a series file whose header is not that of its folder
        (`obserwator._camels.SERIES_HEADERS`), or an attribute file whose first
        column is not ``gauge_id``; ``data_error`` if a member cannot be read.
    """
    try:
        for kind, files in found.series.items():
            expected = list(SERIES_HEADERS[kind])
            for member in files.values():
                if _header(archive, member) != expected:
                    raise layout_error(
                        version,
                        name,
                        message(
                            "camels.layout_header",
                            member=member,
                            expected=",".join(expected),
                        ),
                    )
        for _, member in found.attributes:
            header = _header(archive, member)
            if not header or header[0] != "gauge_id":
                raise layout_error(
                    version,
                    name,
                    message("camels.layout_attribute_header", member=member),
                )
    except (BadZipFile, OSError, UnicodeDecodeError, EOFError) as exc:
        raise layout_error(version, name, message("camels.layout_no_zip")) from exc


def _hydro_year(day: date) -> int:
    """The hydrological year (November to October) of a day."""
    return day.year + 1 if day.month >= 11 else day.year


def _number(text: str, member: str, line: int, column: str) -> float | None:
    """A cell's value: None for an empty cell, else a finite number."""
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise ObserwatorDataError(
            message(
                "camels.bad_number",
                member=member,
                line=line,
                column=column,
                value=repr(text)[:40],
            ),
            details={"file": member, "line": line, "column": column},
        )
    return value


def _rows(
    stream: IO[str], member: str, expected: tuple[str, ...]
) -> Iterator[tuple[int, list[str]]]:
    """The data rows of a series file with their line numbers, each of its columns."""
    reader = csv.reader(stream)
    header = next(reader, [])
    if tuple(header) != expected:
        raise ObserwatorDataError(
            message("camels.layout_header", member=member, expected=",".join(expected)),
            details={"reason": "release_layout", "file": member},
        )
    for line, row in enumerate(reader, start=2):
        if not row:
            continue
        if len(row) != len(expected):
            raise ObserwatorDataError(
                message(
                    "camels.bad_row",
                    member=member,
                    line=line,
                    found=len(row),
                    expected=len(expected),
                ),
                details={"file": member, "line": line},
            )
        yield line, row


def _records(
    stream: IO[str], *, member: str, dataset: str, station: str
) -> Iterator[NormalizedRecord]:
    """The records of one gauge's file of a series dataset, a row a day."""
    kind, columns = SERIES[dataset]
    expected = SERIES_HEADERS[kind]
    place = {column: index for index, column in enumerate(expected)}
    chosen = [(variable, place[column]) for variable, column in columns.items()]
    for line, row in _rows(stream, member, expected):
        text = row[0]
        if not _DATE.fullmatch(text):
            raise ObserwatorDataError(
                message("camels.bad_date", member=member, line=line, value=text[:40]),
                details={"file": member, "line": line},
            )
        try:
            day = date.fromisoformat(text)
        except ValueError as exc:
            raise ObserwatorDataError(
                message("camels.bad_date", member=member, line=line, value=text[:40]),
                details={"file": member, "line": line},
            ) from exc
        measurements: dict[str, Measurement] = {}
        for variable, index in chosen:
            value = _number(row[index], member, line, expected[index])
            measurements[variable] = Measurement(
                value, "missing" if value is None else "value"
            )
        yield NormalizedRecord(
            station_code=station,
            dataset=dataset,
            date=day,
            hydro_year=_hydro_year(day),
            period=None,
            measurements=measurements,
        )


def series_records(
    archive: ZipFile,
    found: Layout,
    dataset: str,
    /,
    *,
    stations: Collection[str] | None = None,
) -> Iterator[NormalizedRecord]:
    """
    The records of a series dataset of the data root, gauge by gauge.

    Parameters
    ----------
    archive : zipfile.ZipFile
        The release's ZIP.
    found : Layout
        Its members (`layout`).
    dataset : str
        One of `SERIES`.
    stations : collection of str or None, optional
        Only these gauges' files are read (a series of chosen stations); None reads
        every gauge.

    Yields
    ------
    NormalizedRecord
        A day of a gauge, in the order of the gauges' codes and of the days.

    Raises
    ------
    ObserwatorDataError
        A file of another header, a row of another width, a date or a number that is
        none; ``data_error`` if a member cannot be read.
    """
    kind, _ = SERIES[dataset]
    files = found.series[kind]
    for station in sorted(files):
        if stations is not None and station not in stations:
            continue
        member = files[station]
        try:
            with _text(archive, member) as stream:
                yield from _records(
                    stream, member=member, dataset=dataset, station=station
                )
        except (BadZipFile, OSError, UnicodeDecodeError, EOFError) as exc:
            raise ObserwatorDataError(
                message("camels.layout_no_zip"), details={"file": member}
            ) from exc


def parse_camels_series(
    content: bytes, /, *, filename: str, dataset: str, station: str
) -> Iterator[NormalizedRecord]:
    r"""
    Parse one member file of a CAMELS-PL release into the records of a series dataset.

    Parameters
    ----------
    content : bytes
        The file's bytes, UTF-8 CSV as a release publishes it: a gauge's
        ``CAMELS_PL_hydromet_timeseries_<code>.csv`` (``pl.camels.forcing_eobs_daily``),
        ``CAMELS_PL_g2dc_pl_<code>.csv`` (``pl.camels.forcing_g2dc_daily``) or
        ``CAMELS_PL_discharge_sim_<code>.csv`` (``pl.camels.simulations_daily``).
    filename : str
        Its name in error messages.
    dataset : str
        The series dataset whose variables to read.
    station : str
        The gauge's IMGW-PIB code.

    Yields
    ------
    NormalizedRecord
        A day of the gauge with every variable of the dataset (``missing`` for an
        empty cell).

    Raises
    ------
    ObserwatorDataError
        A header other than the release's, a row of another width, a date or a
        number that is none, or bytes that are no UTF-8.
    KeyError
        If ``dataset`` is no series dataset of CAMELS-PL.

    Examples
    --------
    >>> text = b"time,precipitation_mean,precipitation_min,precipitation_max,"
    >>> text += b"precipitation_stdev,minimum_temperature_mean,"
    >>> text += b"maximum_temperature_mean,relative_humidity_mean,wind_speed_mean\n"
    >>> text += b"2019-12-31,1.5,1.5,1.5,0.0,1.7,5.8,77.0,5.7\n"
    >>> record = next(parse_camels_series(text, filename="CAMELS_PL_g2dc_pl_153220310.csv",
    ...     dataset="pl.camels.forcing_g2dc_daily", station="153220310"))
    >>> record.measurements["Tmax"].value
    5.8
    """
    if not _GAUGE.fullmatch(station):
        raise ObserwatorDataError(
            message("camels.bad_gauge", member=filename, line=0, value=station[:40]),
            details={"file": filename},
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ObserwatorDataError(
            message("camels.layout_no_zip"), details={"file": filename}
        ) from exc
    yield from _records(
        io.StringIO(text, newline=""), member=filename, dataset=dataset, station=station
    )


def _value(text: str) -> float | str | None:
    """An attribute's cell: None empty, a finite number where it is one, else its text."""
    stripped = text.strip()
    if stripped == "":
        return None
    try:
        value = float(stripped)
    except ValueError:
        return stripped
    return value if math.isfinite(value) else stripped


def read_attributes(
    archive: ZipFile, found: Layout, /
) -> dict[str, dict[str, dict[str, float | str | None]]]:
    """
    The nine attribute files of every gauge, grouped by file.

    Parameters
    ----------
    archive : zipfile.ZipFile
        The release's ZIP.
    found : Layout
        Its members (`layout`).

    Returns
    -------
    dict
        By gauge code (sorted), by group (in the order of the files) the attributes
        of the gauge's row as published (``gauge_id`` left out): a number, a text or
        None for an empty cell; a gauge without a row in a file (BDOT10k's only
        holds the catchments wholly inside Poland) has no group of it.

    Raises
    ------
    ObserwatorDataError
        A row of another width than its header, a gauge code that is no nine digits
        or one given twice in a file; ``data_error`` if a member cannot be read.
    """
    gauges: dict[str, dict[str, dict[str, float | str | None]]] = {}
    for group, member in found.attributes:
        seen: set[str] = set()
        try:
            with _text(archive, member) as stream:
                reader = csv.reader(stream)
                header = next(reader, [])
                for line, row in enumerate(reader, start=2):
                    if not row:
                        continue
                    if len(row) != len(header):
                        raise ObserwatorDataError(
                            message(
                                "camels.bad_row",
                                member=member,
                                line=line,
                                found=len(row),
                                expected=len(header),
                            ),
                            details={"file": member, "line": line},
                        )
                    gauge = row[0].strip()
                    if not _GAUGE.fullmatch(gauge):
                        raise ObserwatorDataError(
                            message(
                                "camels.bad_gauge",
                                member=member,
                                line=line,
                                value=gauge[:40],
                            ),
                            details={"file": member, "line": line},
                        )
                    if gauge in seen:
                        raise ObserwatorDataError(
                            message("camels.gauge_twice", member=member, gauge=gauge),
                            details={"file": member, "gauge": gauge},
                        )
                    seen.add(gauge)
                    gauges.setdefault(gauge, {})[group] = {
                        column: _value(cell)
                        for column, cell in zip(header[1:], row[1:], strict=True)
                    }
        except (BadZipFile, OSError, UnicodeDecodeError, EOFError) as exc:
            raise ObserwatorDataError(
                message("camels.layout_no_zip"), details={"file": member}
            ) from exc
    return {gauge: gauges[gauge] for gauge in sorted(gauges)}
