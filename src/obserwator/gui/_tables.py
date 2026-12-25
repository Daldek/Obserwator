"""
A table of the station panel as a CSV file.

``POST api/files/table/{code}`` takes a table the page shows, ``{"table": id,
"analyses": [ids], "datasets": [keys], "columns": [names], "rows": [[cells]]}`` as
``application/json`` of at most `BODY_MAX_BYTES` from the GUI's own page, and answers
the file. The page gives the cells (a program's numbers as its result holds them, never
as the page writes them); the server gives everything else, so a table's file is named
and attributed in the one place every other file of Obserwator is: its name by
`obserwator._file_names.table_file_name`, its ``attribution`` and ``terms_notice``
columns from `obserwator.attribution`, the lines of the stored analyses the table shows
(as „Wyniki analiz” carries them) or of the datasets it shows (as their series files),
one line per cell from the first row down (Nogat DEV-20.5). The CSV is that of
`export_series` and `export_analyses`: UTF-8, comma, decimal dot without exponent,
CRLF, ``true``/``false``, an empty cell for no value.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from obserwator.attribution import Attribution
from obserwator.gui._http import GuiError
from obserwator.messages import message
from obserwator.store.analyses import _cell
from obserwator.store.export import _csv_line, _csv_lines, _with_lines

BODY_MAX_BYTES = 2 * 1024 * 1024
"""The largest body of ``POST api/files/table/{code}`` [bytes]; above it ``413``."""
FILE_MAX_BYTES = 8 * 1024 * 1024
"""The largest file made of a table [bytes]; above it ``413``. A table's text is as long in
the file as in the body, but a number written with an exponent there is longer here."""
MAX_COLUMNS = 100
"""The most columns of a table."""
MAX_ROWS = 20_000
"""The most rows of a table."""
MAX_NAME = 200
"""The longest column name [characters]."""
MAX_TEXT = 2000
"""The longest text of a cell [characters]."""
MAX_SOURCES = 20
"""The most analyses and the most datasets a table names."""
TABLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
"""A table's id: letters, digits, dots, underscores and hyphens (`table_file_name`)."""
BODY_KEYS = frozenset({"table", "analyses", "datasets", "columns", "rows"})
_LINE_COLUMNS = frozenset({"attribution", "terms_notice"})

Cell = str | int | float | bool | None


@dataclass(frozen=True)
class TableFile:
    """
    A table the page sent, checked.

    Attributes
    ----------
    table : str
        Its id (`TABLE_ID`).
    analyses, datasets : tuple of str
        The analysis ids and the dataset keys its numbers come from, each once.
    columns : tuple of str
        Its column names.
    rows : tuple of tuple
        Its rows, one cell per column.
    """

    table: str
    analyses: tuple[str, ...]
    datasets: tuple[str, ...]
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]


def _invalid(text: str, **details: object) -> GuiError:
    return GuiError("validation_error", text, details=details)


def _no_constant(name: str) -> object:
    raise ValueError(name)


def _names(value: object, field: str) -> tuple[str, ...]:
    """A list of at most `MAX_SOURCES` ids, each once in the order given."""
    if (
        not isinstance(value, list)
        or len(value) > MAX_SOURCES
        or not all(
            isinstance(item, str) and 0 < len(item) <= MAX_NAME for item in value
        )
    ):
        raise _invalid(
            message("gui.errors.table_bad_sources", maximum=MAX_SOURCES),
            option=field,
        )
    return tuple(dict.fromkeys(value))


def _good_cell(value: object) -> bool:
    if value is None or isinstance(value, bool | int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, str) and len(value) <= MAX_TEXT


def parse_table(body: bytes) -> TableFile:
    """
    Check the body of ``POST api/files/table/{code}``.

    Parameters
    ----------
    body : bytes
        UTF-8 JSON ``{"table", "analyses", "datasets", "columns", "rows"}``; ``analyses``
        and ``datasets`` may be left out, not both empty.

    Returns
    -------
    TableFile
        The table.

    Raises
    ------
    GuiError
        ``validation_error`` naming the field that is not as described
        (``details.option``).
    """
    try:
        document = json.loads(body.decode("utf-8"), parse_constant=_no_constant)
    except (ValueError, RecursionError):
        raise _invalid(message("gui.errors.table_not_json"), reason="json") from None
    if (
        not isinstance(document, dict)
        or not set(document) <= BODY_KEYS
        or not {"table", "columns", "rows"} <= set(document)
    ):
        raise _invalid(message("gui.errors.table_bad_shape"), reason="shape")
    table = document["table"]
    if not isinstance(table, str) or TABLE_ID.fullmatch(table) is None:
        raise _invalid(
            message("gui.errors.table_bad_id", value=str(table)[:MAX_NAME]),
            option="table",
        )
    analyses = _names(document.get("analyses", []), "analyses")
    datasets = _names(document.get("datasets", []), "datasets")
    if not analyses and not datasets:
        raise _invalid(message("gui.errors.table_no_source"), option="analyses")
    columns = document["columns"]
    if (
        not isinstance(columns, list)
        or not 0 < len(columns) <= MAX_COLUMNS
        or not all(
            isinstance(name, str) and 0 < len(name) <= MAX_NAME for name in columns
        )
        or len(set(columns)) != len(columns)
        or _LINE_COLUMNS & set(columns)
    ):
        raise _invalid(
            message(
                "gui.errors.table_bad_columns", maximum=MAX_COLUMNS, length=MAX_NAME
            ),
            option="columns",
        )
    rows = document["rows"]
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_ROWS:
        raise _invalid(
            message("gui.errors.table_bad_row_count", maximum=MAX_ROWS),
            option="rows",
        )
    for number, row in enumerate(rows, start=1):
        if (
            not isinstance(row, list)
            or len(row) != len(columns)
            or not all(_good_cell(value) for value in row)
        ):
            raise _invalid(
                message("gui.errors.table_bad_row", row=number, length=MAX_TEXT),
                option="rows",
                value=number,
            )
    return TableFile(
        table=table,
        analyses=analyses,
        datasets=datasets,
        columns=tuple(columns),
        rows=tuple(tuple(row) for row in rows),
    )


def table_csv(
    columns: Sequence[str], rows: Sequence[Sequence[Cell]], lines: Attribution
) -> str:
    """
    A table as CSV with its lines in the trailing columns (Nogat DEV-20.5).

    Parameters
    ----------
    columns : sequence of str
        The column names.
    rows : sequence of sequences
        The cells: None empty, a bool ``true`` or ``false``, a number with a decimal
        dot and no exponent, a text as it is.
    lines : Attribution
        The lines of the data the table shows.

    Returns
    -------
    str
        The header and the rows, comma-separated, CRLF.

    Raises
    ------
    GuiError
        ``validation_error`` (``details.reason`` ``too_large``) for a file larger than
        `FILE_MAX_BYTES`, before the rest of it is made.
    """
    cells = ([_cell(value) for value in row] for row in rows)
    found = [_csv_line([*columns, "attribution", "terms_notice"])]
    size = 0
    for line in _csv_lines(_with_lines(cells, lines)):
        size += len(line.encode("utf-8"))
        if size > FILE_MAX_BYTES:
            raise _invalid(
                message(
                    "gui.errors.table_file_too_large", limit=FILE_MAX_BYTES // 1024
                ),
                reason="too_large",
                maximum=FILE_MAX_BYTES,
            )
        found.append(line)
    return "".join(found)


def lines_of(
    summaries: Sequence[dict[str, Any]], analyses: Sequence[str]
) -> Attribution:
    """The merged lines of the stored analyses ``analyses`` among ``summaries``."""
    merged = Attribution()
    for item in summaries:
        if item["analysis"] in analyses:
            merged |= Attribution(
                tuple(item.get("attribution") or ()),
                tuple(item.get("terms_notice") or ()),
            )
    return merged
