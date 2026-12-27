"""Shared IMGW CSV decoding, date conventions, and safe ZIP member iteration."""

import csv
import io
import math
import re
import zlib
from collections.abc import Iterator
from datetime import date
from zipfile import BadZipFile, ZipFile

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message, reason

IMGW_ENCODING = "cp1250"
MISSING_WATER_LEVEL = 9999
MISSING_FLOW = 99999.999
MISSING_TEMP = 99.9
EXTREMUM_MAP = {1: "min", 2: "mean", 3: "max"}
PERIOD_MAP = {13: "winter", 14: "summer", 15: "annual"}
HYDRO_TO_CALENDAR_MONTH = {1: 11, 2: 12, **{index + 2: index for index in range(1, 11)}}
_COLUMN_CODE = re.compile(r"[A-Za-z_]+")


def hydro_to_calendar_date(hydro_year: int, hydro_month: int, day: int) -> date:
    """
    Convert a hydrological-year date to a calendar date.

    The Polish hydrological year runs from November 1 to October 31, so
    hydrological months 1 and 2 (November, December) fall in the calendar
    year preceding ``hydro_year`` and months 3-12 map to January-October.

    Parameters
    ----------
    hydro_year : int
        Hydrological year.
    hydro_month : int
        Month index within the hydrological year (1 = November, 12 = October).
    day : int
        Day of the month.

    Returns
    -------
    datetime.date
        Corresponding calendar date.

    Raises
    ------
    KeyError
        If ``hydro_month`` is outside 1-12.
    ValueError
        If ``day`` does not exist in the resulting calendar month.
    """
    return date(
        hydro_year - (hydro_month <= 2), HYDRO_TO_CALENDAR_MONTH[hydro_month], day
    )


def _finite(value: str) -> float:
    """The number in a cell; ``ValueError`` for another text, ``nan`` and ``inf`` too."""
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"could not convert string to float: {value!r}")
    return parsed


def _safe_float(value: str, missing_value: float) -> float | None:
    try:
        parsed = _finite(value)
        return None if abs(parsed - missing_value) < 0.001 else parsed
    except ValueError:
        return None


def _safe_int(value: str) -> int | None:
    try:
        return int(value.strip())
    except ValueError:
        return None


def _decode_content(content: bytes, encoding: str = IMGW_ENCODING) -> str:
    # UTF-8 before cp1250, which reads nearly every UTF-8 text without an error.
    order: tuple[str, ...] = (
        ("utf-8", encoding) if encoding == IMGW_ENCODING else (encoding, "utf-8")
    )
    if content.startswith(b"\xef\xbb\xbf"):
        order = ("utf-8-sig",)
    for name in order:
        try:
            return content.decode(name)
        except UnicodeDecodeError as exc:
            problem = exc
    raise ObserwatorDataError(
        message("parsing.unreadable_text", encoding=encoding)
    ) from problem


def _detect_delimiter(content: str) -> str:
    first = next((line for line in content.splitlines() if line.strip()), "")
    return ";" if first.count(";") >= first.count(",") else ","


def _iter_rows(content: str, delimiter: str) -> Iterator[list[str]]:
    for row in csv.reader(io.StringIO(content), delimiter=delimiter):
        if len(row) == 1 and delimiter in row[0]:
            row = next(csv.reader(io.StringIO(row[0]), delimiter=delimiter))
        yield row


def _is_header_row(row: list[str]) -> bool:
    """Whether every cell is a column code, e.g. ``kansp,kapost,dorok`` (IMGW 2024+)."""
    return bool(row) and all(
        _COLUMN_CODE.fullmatch(cell.strip().strip('"')) for cell in row
    )


def _check_column_order(row: list[str], codes: tuple[str, ...], filename: str) -> None:
    """
    Refuse a header row that has a code of ``codes`` in another column than theirs.

    The columns are read by their position. A code not in ``codes`` says nothing.
    """
    for column, cell in enumerate(row):
        code = cell.strip().strip('"').lower()
        if code in codes and codes.index(code) != column:
            raise ObserwatorDataError(
                message(
                    "parsing.other_column_order",
                    filename=filename,
                    code=code,
                    column=column + 1,
                    expected=codes.index(code) + 1,
                )
            )


def archive_csv_members(
    data: bytes, *, kind: str | None = None, filename: str | None = None
) -> Iterator[tuple[str, bytes]]:
    """
    Iterate over CSV members of an IMGW ZIP archive without extracting it.

    Members are read into memory only; nothing is written to disk. Archive
    size limits guard against decompression bombs, and every member path is
    validated before that member is read.

    Parameters
    ----------
    data : bytes
        ZIP archive content.
    kind : str or None, optional
        If given, only members whose lowercase name contains this substring
        are yielded.
    filename : str or None, optional
        Archive name used in error messages; "ZIP archive" by default.

    Yields
    ------
    tuple of (str, bytes)
        Member name and its uncompressed content, for every member whose name
        ends with ``.csv`` (case-insensitive) and matches ``kind``.

    Raises
    ------
    ObserwatorDataError
        If the archive has more than 1000 members or more than 256 MiB of
        uncompressed content, contains an absolute, ``..`` or backslash
        member path, contains a CSV member larger than 64 MiB, or cannot be
        read as a ZIP file.
    """
    if filename is None:
        filename = message("parsing.zip_archive")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if (
                len(members) > 1000
                or sum(item.file_size for item in members) > 256 * 1024 * 1024
            ):
                raise ObserwatorDataError(
                    message("parsing.archive_too_large", filename=filename)
                )
            for member in members:
                name = member.filename
                if name.startswith("/") or ".." in name.split("/") or "\\" in name:
                    raise ObserwatorDataError(
                        message(
                            "parsing.path_not_allowed", filename=filename, name=name
                        )
                    )
                if not name.lower().endswith(".csv") or (
                    kind and kind not in name.lower()
                ):
                    continue
                if member.file_size > 64 * 1024 * 1024:
                    raise ObserwatorDataError(
                        message("parsing.csv_too_large", filename=filename, name=name)
                    )
                yield name, archive.read(member)
    except (BadZipFile, OSError, RuntimeError, EOFError, zlib.error) as exc:
        raise ObserwatorDataError(
            message("parsing.unreadable_archive", filename=filename, exc=reason(exc))
        ) from exc
