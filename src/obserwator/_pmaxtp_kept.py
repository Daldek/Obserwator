"""
PMAXTP answers kept by cell of IMGW-PIB's grid (ADR-058).

`obserwator.fetch_pmaxtp`, and so every interface, answers a point from the first of:

1. the deployment's store: the cell of the atlas's current edition in the raw root of
   the settings, whatever its age (``pmaxtp sync`` renews it);
2. the answer kept of the cell, younger than `RENEW` (`near` reads both);
3. IMGW-PIB, whose answer is then kept (`keep`); when it does not answer, an older
   kept one with a notice (`instead`).

A kept answer is one file, ``<cache_dir>/obserwator/pmaxtp/<edition>/<method>/
<indX>_<indY>.json.gz``: the document of a plain ``cell.json`` (``obserwator-pmaxtp/1``
with ``fetched_at`` and PMAXTP's lines), compressed. It is a cache, not a store: a file
that cannot be read, or is of another cell or edition, is as good as none, and the least
recently used files go first past `ENTRIES` or `BYTES`. A file appears whole
(``os.replace``), so the processes of one deployment share the directory without a lock.
"""

from __future__ import annotations

import contextlib
import gzip
import json
import logging
import os
import tempfile
import zlib
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from obserwator import _environment as environment
from obserwator.config import Settings, store_root
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorError,
)
from obserwator.messages import message, reason
from obserwator.models import PMaXTPResult
from obserwator.store.pmaxtp import (
    CELL_SCHEMA,
    Method,
    _cell_document,
    _result,
    read_pmaxtp,
)
from obserwator.store.types import Notice
from obserwator.urls import IMGW_PMAXTP_EDITION

if TYPE_CHECKING:
    from obserwator.store.types import NoticeHook

DIRECTORY = "pmaxtp"
"""Directory of the kept answers in ``<cache_dir>/obserwator``."""
RENEW = timedelta(days=30)
"""How long a kept answer is served before IMGW-PIB is asked again."""
ENTRIES = 10_000
"""How many answers are kept at most, of every edition and method."""
BYTES = 50 * 1024 * 1024
"""How much the kept answers take at most."""
KEPT_INSTEAD = "kept_answer"
"""The notice of an old answer served because IMGW-PIB did not answer."""
STORE_UNREADABLE = "store_unreadable"
"""The notice of a raw root that could not be read, so was passed over."""

# IMGW-PIB's grid, the same for both editions of the atlas: the centre of the cell (0, 0)
# and the size of a cell [°]; indX grows to the east and indY to the south.
_WEST, _NORTH = 13.489588333333, 55.404416666667
_WIDTH, _HEIGHT = 0.01001, 0.01

_LOG = logging.getLogger(__name__)


def cell_of(latitude: float, longitude: float) -> tuple[int, int]:
    """
    The indices (``indX``, ``indY``) of the cell IMGW-PIB answers a point with.

    The point is taken at the four decimals of the address asked; no such point lies on
    the border of two cells. A point outside the grid has indices of no cell.
    """
    return (
        round((round(longitude, 4) - _WEST) / _WIDTH),
        round((_NORTH - round(latitude, 4)) / _HEIGHT),
    )


def _directory() -> Path:
    cache: Path = Settings().cache_dir
    return (cache / environment.TOOL / DIRECTORY).expanduser().absolute()


def _file(method: Method, cell: tuple[int, int]) -> Path:
    name = f"{cell[0]}_{cell[1]}.json.gz"
    return _directory() / IMGW_PMAXTP_EDITION / method / name


def _old(result: PMaXTPResult) -> bool:
    fetched = datetime.fromisoformat(str(result.fetched_at))
    # A time ahead of the clock by as much is no age to trust either.
    return abs(datetime.now(UTC) - fetched) >= RENEW


def stands_in(result: PMaXTPResult) -> bool:
    """Whether a result is an old kept answer, served since IMGW-PIB did not answer."""
    return result.source == "kept" and _old(result)


def _stored(
    latitude: float,
    longitude: float,
    method: Method,
    cell: tuple[int, int],
    on_notice: NoticeHook | None,
) -> PMaXTPResult | None:
    """The point's cell in the raw root of the settings; None without one."""
    root = store_root(kind="raw")
    if not root.marker_exists:
        return None
    try:
        found = read_pmaxtp(root.root, ind_x=cell[0], ind_y=cell[1], method=method)
    except (ObserwatorError, OSError) as exc:
        code = exc.code if isinstance(exc, ObserwatorError) else "io_error"
        if code != "not_found" and on_notice is not None:
            on_notice(
                Notice(
                    "warning",
                    STORE_UNREADABLE,
                    message("pmaxtp.store_passed_over", code=code),
                )
            )
        return None
    return found.model_copy(update={"latitude": latitude, "longitude": longitude})


def _kept(
    latitude: float, longitude: float, method: Method, cell: tuple[int, int]
) -> PMaXTPResult | None:
    """The answer kept of the point's cell, whatever its age; None without one."""
    path = _file(method, cell)
    try:
        document = json.loads(gzip.decompress(path.read_bytes()))
        if (
            document["schema"],
            document["edition"],
            document["method"],
            document["ind_x"],
            document["ind_y"],
        ) != (CELL_SCHEMA, IMGW_PMAXTP_EDITION, method, *cell):
            return None
        result = _result(
            document,
            latitude=latitude,
            longitude=longitude,
            fetched_at=datetime.fromisoformat(document["fetched_at"]),
            source="kept",
        )
    except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError):
        return None
    with contextlib.suppress(OSError):
        os.utime(path)  # the time of its last use (`_bound`)
    return result


def near(
    latitude: float,
    longitude: float,
    method: Method,
    *,
    on_notice: NoticeHook | None = None,
) -> PMaXTPResult | None:
    """
    PMAXTP of a point without a request: from the store, else the answer kept.

    Parameters
    ----------
    latitude, longitude : float
        The point.
    method : {"POT", "AMP"}
        The method of the PMAXTP model.
    on_notice : NoticeHook or None, optional
        Called with a ``store_unreadable`` warning when the raw root cannot be read.

    Returns
    -------
    PMaXTPResult or None
        ``source`` ``"store"`` or ``"kept"``; None when IMGW-PIB is to be asked: the
        cell is neither stored nor kept, or was kept `RENEW` ago or earlier.
    """
    cell = cell_of(latitude, longitude)
    if min(cell) < 0:
        return None
    stored = _stored(latitude, longitude, method, cell, on_notice)
    if stored is not None:
        return stored
    kept = _kept(latitude, longitude, method, cell)
    return None if kept is None or _old(kept) else kept


def instead(
    error: ObserwatorConnectionError | ObserwatorDataError,
    latitude: float,
    longitude: float,
    method: Method,
    *,
    on_notice: NoticeHook | None = None,
) -> PMaXTPResult:
    """
    The answer kept of a point's cell, whatever its age, in place of a failed request.

    Parameters
    ----------
    error : ObserwatorConnectionError or ObserwatorDataError
        Why IMGW-PIB gave no answer.
    latitude, longitude : float
        The point.
    method : {"POT", "AMP"}
        The method of the PMAXTP model.
    on_notice : NoticeHook or None, optional
        Called with a ``kept_answer`` warning: the date of the answer and the failure.

    Returns
    -------
    PMaXTPResult
        ``source`` ``"kept"``, ``fetched_at`` the time of that answer.

    Raises
    ------
    ObserwatorConnectionError
        ``source_unavailable`` naming the atlas, with the ``details`` of ``error``, when
        no answer of the cell is kept.
    ObserwatorDataError
        ``error`` itself, when no answer of the cell is kept.
    """
    cell = cell_of(latitude, longitude)
    kept = None if min(cell) < 0 else _kept(latitude, longitude, method, cell)
    if kept is None:
        _unavailable(error)
    if on_notice is not None:
        on_notice(
            Notice(
                "warning",
                KEPT_INSTEAD,
                message(
                    "pmaxtp.kept_instead",
                    edition=IMGW_PMAXTP_EDITION,
                    date=str(kept.fetched_at)[:10],
                    error=error.detail,
                ),
            )
        )
    return kept


def _unavailable(error: ObserwatorConnectionError | ObserwatorDataError) -> NoReturn:
    if isinstance(error, ObserwatorDataError):
        raise error
    raise ObserwatorConnectionError(
        message(
            "pmaxtp.atlas_unavailable",
            edition=IMGW_PMAXTP_EDITION,
            error=error.detail,
        ),
        details=error.details,
        hint=error.hint,
    ) from error


def keep(payload: Mapping[str, Any], result: PMaXTPResult, method: Method) -> None:
    """
    Keep an answer of IMGW-PIB for the points of its cell; never fail.

    An answer that names no cell, or another one than the grid gives for the point
    (`cell_of`), is not kept: it would be served for points it is not of. A file that
    cannot be written is one warning record; the answer is served all the same.

    Parameters
    ----------
    payload : Mapping
        The answer's decoded body.
    result : PMaXTPResult
        The result made of it: its point and ``fetched_at``.
    method : {"POT", "AMP"}
        The method asked.
    """
    cell = cell_of(result.latitude, result.longitude)
    try:
        document = _cell_document(payload, method, result.latitude, result.longitude)
    except ObserwatorDataError as exc:
        _LOG.warning(
            "%s",
            message("pmaxtp.answer_not_kept", reason=exc.detail),
            extra={"event": "pmaxtp_not_kept"},
        )
        return
    why: str
    answered = (document["ind_x"], document["ind_y"])
    if answered != cell:
        why = message("pmaxtp.cell_not_expected", cell=cell, answered=answered)
    else:
        try:
            _write(
                _file(method, cell), {**document, "fetched_at": str(result.fetched_at)}
            )
            return
        except OSError as exc:
            why = reason(exc)
    _LOG.warning(
        "%s",
        message("pmaxtp.answer_not_kept", reason=why),
        extra={"event": "pmaxtp_not_kept"},
    )


def _write(path: Path, document: Mapping[str, Any]) -> None:
    """Put a kept answer in place whole, then drop the least used past the bounds."""
    text = json.dumps(document, ensure_ascii=False, separators=(",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(gzip.compress(text.encode("utf-8")))
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise
    _bound(path.parents[2])


def _bound(directory: Path) -> None:
    """Remove the least recently used files past `ENTRIES` or `BYTES`, any edition's."""
    found: list[tuple[float, int, str]] = []
    for folder, _, names in os.walk(directory):
        for name in names:
            path = os.path.join(folder, name)
            # Another process may remove a file at any time.
            with contextlib.suppress(FileNotFoundError):
                status = os.stat(path)
                found.append((status.st_mtime, status.st_size, path))
    count, size = len(found), sum(entry[1] for entry in found)
    if count <= ENTRIES and size <= BYTES:
        return
    for _, length, path in sorted(found):
        if count <= ENTRIES and size <= BYTES:
            return
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        count, size = count - 1, size - length
