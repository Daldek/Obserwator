"""
A CAMELS release's ZIP: its layout, its daily series and its attributes (ADR-036, ADR-073).

A release is one ZIP (`obserwator._camels`); what it holds is its dataset's
(`CamelsData`: CAMELS-PL's here, CAMELS-CZ's in `obserwator._parsing.camels_cz`). `layout` finds the members Obserwator reads
by their path pattern below any root folder and refuses a ZIP whose layout differs (a
member missing or found twice, the series folders holding other gauges);
`check_headers` refuses a series file of another header and an attribute file whose
first column is no ``gauge_id``. Both raise ``data_error`` with ``details.reason``
``release_layout`` naming the release, before anything is written.

`series_records` gives the records of one series of the data root, a
gauge's file at a time, each row one day with a value or ``missing`` for every
variable (an empty cell); `parse_camels_series` does it for one member file of CAMELS-PL.
`read_attributes` gives the attribute files of every gauge, grouped by file, a
number where the cell is one and its text otherwise (``jja``, ``1955-11-01``), None for
an empty cell. Values are taken as published, a simulated negative discharge of the
LSTM included (model output, never corrected). The observed discharge, specific
discharge and water level, which CAMELS-PL took from IMGW-PIB and Obserwator holds from
IMGW-PIB itself, are read by no series (ADR-036).
"""

from __future__ import annotations

import csv
import io
import math
import re
import zlib
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from typing import IO
from zipfile import BadZipFile, ZipFile

from obserwator._camels import CAMELS_PL, CamelsData, Release, SeriesKind
from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import Message, message
from obserwator.models import Measurement, NormalizedRecord
from obserwator.variables import source_codes

__all__ = [
    "FORCING_EOBS",
    "FORCING_G2DC",
    "SERIES",
    "SIMULATIONS",
    "Layout",
    "Reads",
    "check_headers",
    "columns_of",
    "file_text",
    "gauge_records",
    "layout",
    "layout_error",
    "parse_camels_series",
    "read_attributes",
    "series_records",
]

FORCING_EOBS = "pl.camels.forcing_eobs_daily"
"""The daily catchment means of E-OBS v33.0e (ADR-036 C8)."""
FORCING_G2DC = "pl.camels.forcing_g2dc_daily"
"""The daily catchment means of G2DC-PL+ (to 2019)."""
SIMULATIONS = "pl.camels.simulations_daily"
"""The LSTM and HBV simulations and the PET of Hargreaves and of Penman–Monteith."""


Reads = tuple[SeriesKind, Mapping[str, str]]
"""What a series dataset reads: its series folder and the column of each variable."""


def columns_of(
    provider: str, dataset: str, variables: Iterable[str]
) -> Mapping[str, str]:
    """The column of each variable of a dataset, in this order, by the registry."""
    columns = {
        variable: code for code, variable in source_codes(provider, dataset).items()
    }
    return {variable: columns[variable] for variable in variables}


SERIES: Mapping[str, Reads] = {
    FORCING_EOBS: (
        "eobs",
        columns_of(
            "CAMELS",
            FORCING_EOBS,
            (
                "P",
                "P_min",
                "P_max",
                "P_sd",
                "Tmean",
                "Tmax",
                "Tmin",
                "wind_speed",
                "humidity",
                "irradiance",
                "pressure_sea",
            ),
        ),
    ),
    FORCING_G2DC: (
        "g2dc",
        columns_of(
            "CAMELS",
            FORCING_G2DC,
            ("P", "P_min", "P_max", "P_sd", "Tmax", "Tmin", "wind_speed", "humidity"),
        ),
    ),
    # ``simulation_period`` labels the same calendar windows in every file (the data
    # description, 6.3: validation 2000-11-01 to 2005-10-31, training to 2015-12-31,
    # testing from 2016-01-01): the variable notes name them, no column repeats them.
    SIMULATIONS: (
        "simulations",
        columns_of(
            "CAMELS",
            SIMULATIONS,
            (
                "q_lstm",
                "Q_lstm",
                "q_lstm_sd",
                "q_hbv",
                "Q_hbv",
                "q_hbv_sd",
                "PET_hargreaves",
                "PET_penman",
            ),
        ),
    ),
}
"""Of each series dataset: the folder it reads and the column of each of its variables."""

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TEXTS = frozenset({"gauge_name"})
"""Attributes that stay a text though a cell may look like a number."""


@dataclass(frozen=True)
class Layout:
    """
    The members of a release's ZIP that Obserwator reads, found by their pattern.

    Attributes
    ----------
    series : Mapping of str to Mapping of str to str
        Of each series folder (CAMELS-PL: ``eobs``, ``g2dc``, ``simulations``) the
        member of each gauge.
    attributes : tuple of (str, str)
        The attribute files: their group in the catalog's ``camels`` object and their
        member, in the order of `Release.attribute_files`.
    code_table : str or None
        The member with the provider's code of each gauge (`CamelsData.code_table`).
    """

    series: Mapping[SeriesKind, Mapping[str, str]]
    attributes: tuple[tuple[str, str], ...]
    code_table: str | None = None


def layout_error(
    data: CamelsData, item: Release, problem: Message
) -> ObserwatorDataError:
    """
    The refusal of a release's ZIP whose layout or bytes differ (``release_layout``).

    Parameters
    ----------
    data : CamelsData
        The dataset of the release.
    item : Release
        The release the ZIP was asked as.
    problem : Message
        What differs (a ``camels.layout_*`` message).

    Returns
    -------
    ObserwatorDataError
        ``data_error`` with ``details.reason`` ``release_layout``, ``details.release``
        and ``details.file``, and the hint naming the supported releases.
    """
    return ObserwatorDataError(
        message(
            "camels.release_layout",
            data=data.name,
            version=item.version,
            name=item.file,
            problem=problem,
        ),
        details={
            "reason": "release_layout",
            "release": item.version,
            "file": item.file,
        },
        hint=message("camels.release_layout_hint", supported=data.supported),
    )


def _single(
    members: Iterable[str], pattern: re.Pattern[str], data: CamelsData, item: Release
) -> str:
    """The one member a pattern finds; ``release_layout`` for none or several."""
    found = [member for member in members if pattern.search(member)]
    if len(found) == 1:
        return found[0]
    raise layout_error(
        data,
        item,
        message("camels.layout_member_twice", count=len(found), pattern=pattern.pattern)
        if found
        else message("camels.layout_member_missing", pattern=pattern.pattern),
    )


def layout(names: Iterable[str], /, *, data: CamelsData, item: Release) -> Layout:
    """
    Find the members a release's ZIP must hold, by their path pattern.

    Parameters
    ----------
    names : iterable of str
        The member names of the ZIP (its central directory).
    data : CamelsData
        The dataset, whose patterns find the members.
    item : Release
        The release the ZIP was asked as (named in a refusal).

    Returns
    -------
    Layout
        The members of the series folders, the attribute files and the code table.

    Raises
    ------
    ObserwatorDataError
        ``release_layout``: an attribute file or the code table missing or found twice, a series
        folder empty or a gauge's file found twice, or the series folders holding
        other gauges.
    """
    members = [member for member in names if not member.endswith("/")]
    attributes = tuple(
        (group, _single(members, pattern, data, item))
        for group, pattern in item.attribute_files
    )
    code_table = (
        None
        if data.code_table is None
        else _single(members, data.code_table, data, item)
    )
    series: dict[SeriesKind, dict[str, str]] = {}
    for kind, pattern in data.series_files.items():
        files: dict[str, str] = {}
        for member in members:
            matched = pattern.search(member)
            if matched is None:
                continue
            if matched[1] in files:
                raise layout_error(
                    data,
                    item,
                    message(
                        "camels.layout_member_twice", count=2, pattern=pattern.pattern
                    ),
                )
            files[matched[1]] = member
        if not files:
            raise layout_error(
                data,
                item,
                message("camels.layout_member_missing", pattern=pattern.pattern),
            )
        series[kind] = files
    kinds = list(series)
    for other in kinds[1:]:
        if set(series[other]) != set(series[kinds[0]]):
            raise layout_error(
                data,
                item,
                message("camels.layout_gauges", first=kinds[0], second=other),
            )
    return Layout(series, attributes, code_table)


def _text(archive: ZipFile, member: str) -> IO[str]:
    """A member as text: UTF-8 (a byte-order mark skipped), its line ends kept for csv."""
    return io.TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="")


def _header(archive: ZipFile, member: str) -> list[str]:
    """The first row of a member (none of an empty one)."""
    with _text(archive, member) as stream:
        return next(csv.reader(stream), [])


def check_headers(
    archive: ZipFile, found: Layout, /, *, data: CamelsData, item: Release
) -> None:
    """
    Check the header of every member a release's series and catalog read.

    Parameters
    ----------
    archive : zipfile.ZipFile
        The release's ZIP.
    found : Layout
        Its members (`layout`).
    data : CamelsData
        The dataset, whose headers the files must have.
    item : Release
        The release (named in a refusal).

    Raises
    ------
    ObserwatorDataError
        ``release_layout``: a series file whose header is not that of its folder
        (`CamelsData.series_headers`), or an attribute file whose first
        column is not ``gauge_id``; ``data_error`` if a member cannot be read.
    """
    try:
        for kind, files in found.series.items():
            expected = data.series_headers[kind]
            for member in files.values():
                if tuple(_header(archive, member)) != expected:
                    raise layout_error(
                        data,
                        item,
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
                    data,
                    item,
                    message("camels.layout_attribute_header", member=member),
                )
    except (BadZipFile, OSError, UnicodeDecodeError, EOFError, zlib.error) as exc:
        raise layout_error(data, item, message("camels.layout_no_zip")) from exc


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
    if tuple(next(reader, [])) != expected:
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


def gauge_records(
    stream: IO[str],
    /,
    *,
    member: str,
    dataset: str,
    station: str,
    data: CamelsData,
    reads: Reads,
) -> Iterator[NormalizedRecord]:
    """
    The records of one gauge's file of a series dataset, a row a day.

    Parameters
    ----------
    stream : file of str
        The file's text.
    member : str
        Its name in error messages.
    dataset, station : str
        The dataset and the gauge's code of the records.
    data : CamelsData
        The dataset of the CAMELS family, whose header the file must have.
    reads : tuple of (str, Mapping)
        The series folder and the column of each variable (`SERIES`).

    Yields
    ------
    NormalizedRecord
        A day with a value or ``missing`` for every variable.

    Raises
    ------
    ObserwatorDataError
        Another header, a row of another width, a date or a number that is none.
    """
    kind, columns = reads
    expected = data.series_headers[kind]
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
    data: CamelsData,
    reads: Reads,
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
        The dataset of the records.
    data : CamelsData
        The dataset of the CAMELS family the release is of.
    reads : tuple of (str, Mapping)
        The series folder and the column of each variable (`SERIES`).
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
    files = found.series[reads[0]]
    for station in sorted(files):
        if stations is not None and station not in stations:
            continue
        member = files[station]
        try:
            with _text(archive, member) as stream:
                yield from gauge_records(
                    stream,
                    member=member,
                    dataset=dataset,
                    station=station,
                    data=data,
                    reads=reads,
                )
        except (BadZipFile, OSError, UnicodeDecodeError, EOFError, zlib.error) as exc:
            raise ObserwatorDataError(
                message("camels.layout_no_zip"), details={"file": member}
            ) from exc


def file_text(content: bytes, filename: str) -> IO[str]:
    """The text of one member file's bytes; ``data_error`` for bytes that are no UTF-8."""
    try:
        return io.StringIO(content.decode("utf-8-sig"), newline="")
    except UnicodeDecodeError as exc:
        raise ObserwatorDataError(
            message("camels.layout_no_zip"), details={"file": filename}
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
    if not CAMELS_PL.gauge.fullmatch(station):
        raise ObserwatorDataError(
            message(
                "camels.bad_gauge",
                member=filename,
                line=0,
                value=station[:40],
                data=CAMELS_PL.name,
            ),
            details={"file": filename},
        )
    yield from gauge_records(
        file_text(content, filename),
        member=filename,
        dataset=dataset,
        station=station,
        data=CAMELS_PL,
        reads=SERIES[dataset],
    )


def _value(column: str, text: str) -> float | str | None:
    """An attribute's cell: None empty, a finite number where it is one, else its text."""
    stripped = text.strip()
    if stripped == "":
        return None
    if column in _TEXTS:
        return stripped
    try:
        value = float(stripped)
    except ValueError:
        return stripped
    return value if math.isfinite(value) else stripped


def read_attributes(
    archive: ZipFile, found: Layout, /, *, data: CamelsData
) -> dict[str, dict[str, dict[str, float | str | None]]]:
    """
    The attribute files of every gauge, grouped by file.

    Parameters
    ----------
    archive : zipfile.ZipFile
        The release's ZIP.
    found : Layout
        Its members (`layout`).
    data : CamelsData
        The dataset, whose ``gauge`` reads the first cell of a row.

    Returns
    -------
    dict
        By gauge (sorted, as the release names it), by group (in the order of the files) the attributes
        of the gauge's row as published (``gauge_id`` left out): a number, a text or
        None for an empty cell; a gauge without a row in a file (BDOT10k's only
        holds the catchments wholly inside Poland) has no group of it.

    Raises
    ------
    ObserwatorDataError
        A row of another width than its header, a first cell that is no gauge
        or a gauge given twice in a file; ``data_error`` if a member cannot be read.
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
                    named = data.gauge.fullmatch(row[0].strip())
                    if named is None:
                        raise ObserwatorDataError(
                            message(
                                "camels.bad_gauge",
                                member=member,
                                line=line,
                                value=row[0][:40],
                                data=data.name,
                            ),
                            details={"file": member, "line": line},
                        )
                    gauge = named[1]
                    if gauge in seen:
                        raise ObserwatorDataError(
                            message("camels.gauge_twice", member=member, gauge=gauge),
                            details={"file": member, "gauge": gauge},
                        )
                    seen.add(gauge)
                    gauges.setdefault(gauge, {})[group] = {
                        column: _value(column, cell)
                        for column, cell in zip(header[1:], row[1:], strict=True)
                    }
        except (BadZipFile, OSError, UnicodeDecodeError, EOFError, zlib.error) as exc:
            raise ObserwatorDataError(
                message("camels.layout_no_zip"), details={"file": member}
            ) from exc
    return {gauge: gauges[gauge] for gauge in sorted(gauges)}
