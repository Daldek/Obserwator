"""PMAXTP store keyed by the grid cell reported by the IMGW API."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import httpx

from obserwator._version import __version__
from obserwator.attribution import attribution
from obserwator.datasets import (
    ProviderDescriptor,
    _license_document,
    get_dataset,
    get_provider,
)
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.fetch import _check_pmaxtp_payload, _validate_poland_coords
from obserwator.messages import message, reason
from obserwator.models import PMaXTPData, PMaXTPResult
from obserwator.output import (
    Staging,
    chunks_of,
    plan_attribution,
    plan_plain,
    refuse,
    refuse_directory,
    resolve_target,
    write_attribution,
)
from obserwator.store.catalog import (
    LICENSE_NOTICE,
    RootArg,
    _cancelled,
    _http,
    _newest_downloaded,
    _publish_version,
)
from obserwator.store.plain import plain_actions
from obserwator.store.types import (
    Cancel,
    Notice,
    NoticeHook,
    PathArg,
    PlanAction,
    PMaXTPStoreResult,
    Progress,
    ProgressHook,
    StoreHandle,
    StorePlan,
)
from obserwator.store.writer import (
    _canonical,
    _existing,
    _utc,
    _validate_slot,
    lenient_store,
    prepare_store,
    root_conflict_plan,
    version_file,
)
from obserwator.urls import (
    IMGW_PMAXTP_EDITION,
    IMGW_PMAXTP_FIRST_EDITION,
    build_pmaxtp_url,
)

CELL_FILE = "cell.json"
RESPONSE_FILE = "response.json"
CELL_SCHEMA = "obserwator-pmaxtp/1"
PMAXTP_DATASET = "pl.imgw.pmaxtp"
_METHODS = ("POT", "AMP")
_TABLES = ("ks", "sg", "rb")
# A cell is the API answer reformatted: the processed PMAXTP lines (ADR-012).
_LINES = attribution("pmaxtp")

Method = Literal["POT", "AMP"]


def _validate_method(method: object) -> Method:
    if method not in _METHODS:
        raise ObserwatorValidationError(
            message("pmaxtp.unknown_pmaxtp_method_allowed_pot", method=method),
            details={"option": "method", "allowed": list(_METHODS)},
        )
    return cast(Method, method)


def _validate_index(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ObserwatorValidationError(
            message("pmaxtp.cell_index_must_non_negative", name=name, value=value),
            details={"option": name, "value": str(value)},
        )
    return value


def _validate_cell(ind_x: int | None, ind_y: int | None) -> tuple[int, int] | None:
    if ind_x is None and ind_y is None:
        return None
    if ind_x is None or ind_y is None:
        raise ObserwatorValidationError(
            message("pmaxtp.give_both_cell_indices_ind"),
            details={"option": "ind_y" if ind_y is None else "ind_x"},
        )
    return _validate_index("ind_x", ind_x), _validate_index("ind_y", ind_y)


def _slot(method: Method, ind_x: int, ind_y: int) -> str:
    return f"pmaxtp/versions/{method}/{ind_x}_{ind_y}"


def _table(name: str, value: object) -> dict[str, dict[str, float]]:
    if not isinstance(value, Mapping) or not value:
        raise ObserwatorDataError(
            message("pmaxtp.pmaxtp_response_empty_invalid_table", name=name)
        )
    table: dict[str, dict[str, float]] = {}
    for duration, row in value.items():
        if not isinstance(row, Mapping) or not row:
            raise ObserwatorDataError(
                message(
                    "pmaxtp.pmaxtp_response_empty_row", name=name, duration=duration
                )
            )
        values: dict[str, float] = {}
        for probability, number in row.items():
            if isinstance(number, bool) or not isinstance(number, int | float):
                raise ObserwatorDataError(
                    message(
                        "pmaxtp.pmaxtp_response_value_not_number",
                        name=name,
                        duration=duration,
                        probability=probability,
                    )
                )
            values[str(probability)] = number
        table[str(duration)] = values
    return table


def _cell_document(
    payload: object, method: Method, latitude: float, longitude: float
) -> dict[str, Any]:
    """Validate the API response and build the canonical cell document."""
    if not isinstance(payload, Mapping):
        raise ObserwatorDataError(message("pmaxtp.unexpected_format_pmaxtp_response"))
    _check_pmaxtp_payload(payload, latitude, longitude)
    point = payload.get("point")
    data = payload.get("data")
    if not isinstance(point, Mapping):
        raise ObserwatorDataError(message("pmaxtp.pmaxtp_response_has_no_description"))
    try:
        ind_x = _validate_index("indX", point["indX"])
        ind_y = _validate_index("indY", point["indY"])
    except (KeyError, ObserwatorValidationError) as exc:
        raise ObserwatorDataError(
            message("pmaxtp.pmaxtp_response_has_no_valid")
        ) from exc
    center = {"lon": point.get("dataLon"), "lat": point.get("dataLat")}
    if any(
        isinstance(v, bool) or not isinstance(v, int | float) for v in center.values()
    ):
        raise ObserwatorDataError(message("pmaxtp.pmaxtp_response_has_no_cell"))
    if not isinstance(data, Mapping) or not data:
        raise ObserwatorDataError(message("pmaxtp.pmaxtp_response_has_no_data"))
    return {
        "schema": CELL_SCHEMA,
        "method": method,
        "edition": IMGW_PMAXTP_EDITION,
        "ind_x": ind_x,
        "ind_y": ind_y,
        "center": center,
        "data": {name: _table(name, data.get(name)) for name in _TABLES},
        **_LINES.fields(),
    }


def _result(
    document: Mapping[str, Any],
    *,
    latitude: float,
    longitude: float,
    fetched_at: datetime,
    source: Literal["live", "kept", "store"],
) -> PMaXTPResult:
    data = document["data"]
    return PMaXTPResult(
        method=document["method"],
        latitude=latitude,
        longitude=longitude,
        data=PMaXTPData(ks=data["ks"], sg=data["sg"], rb=data["rb"]),
        edition=document.get("edition", IMGW_PMAXTP_FIRST_EDITION),
        fetched_at=_fetched(fetched_at),
        source=source,
    )


def _fetched(moment: datetime) -> str:
    """The time of an answer to the second, as `fetch_pmaxtp` gives it."""
    return f"{moment.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"


def _provider() -> ProviderDescriptor:
    return get_provider(get_dataset(PMAXTP_DATASET).provider)


def _license() -> dict[str, str]:
    license_ = _license_document(get_dataset(PMAXTP_DATASET).license)
    license_["attribution"] = ". ".join(_LINES.attribution)
    return license_


def cell_edition(extra: Mapping[str, Any]) -> str:
    """
    The edition of the atlas a stored cell is of, from its sidecar's ``extra``.

    A cell stored before the editions were named is of the first one.
    """
    return str(extra.get("edition", IMGW_PMAXTP_FIRST_EDITION))


def _stored_cell(
    root: Path, method: Method, ind_x: int, ind_y: int
) -> tuple[tuple[Path, dict[str, Any]] | None, tuple[Path, dict[str, Any]] | None]:
    """The newest version of the current edition and the newest of another one."""
    slot = _validate_slot(root, _slot(method, ind_x, ind_y))
    current: list[tuple[Path, dict[str, Any]]] = []
    other: list[tuple[Path, dict[str, Any]]] = []
    for entry in _existing(slot, CELL_FILE):
        same = cell_edition(entry[1]["extra"]) == IMGW_PMAXTP_EDITION
        (current if same else other).append(entry)
    return _newest_downloaded(current), _newest_downloaded(other)


def _fetch_cell(
    latitude: float,
    longitude: float,
    method: Method,
    expected: tuple[int, int] | None,
) -> tuple[httpx.Response, dict[str, Any], tuple[int, int]]:
    """
    Ask the PMAXTP API for a point and validate the answer.

    Returns
    -------
    tuple
        The response, the canonical cell document built from it and the cell
        indices the API reports.

    Raises
    ------
    ObserwatorValidationError
        If the indices the caller expected differ from the response.
    """
    response = _http("GET", build_pmaxtp_url(latitude, longitude, method=method))
    try:
        payload = response.json()
    except ValueError as exc:
        raise ObserwatorDataError(
            message("pmaxtp.invalid_json_response_from_pmaxtp")
        ) from exc
    document = _cell_document(payload, method, latitude, longitude)
    cell = (document["ind_x"], document["ind_y"])
    if expected is not None and expected != cell:
        raise ObserwatorValidationError(
            message(
                "pmaxtp.given_cell_indices_differ_from",
                expected_x=expected[0],
                expected_y=expected[1],
                cell_x=cell[0],
                cell_y=cell[1],
            )
        )
    return response, document, cell


def _plain_names(method: Method, ind_x: int, ind_y: int) -> tuple[str, str]:
    """Relative names of the two plain files of a cell (ADR-007 D3)."""
    folder = f"{method}/{ind_x}_{ind_y}"
    return f"{folder}/{CELL_FILE}", f"{folder}/{RESPONSE_FILE}"


def _plain_targets(method: Method, cell: tuple[int, int]) -> list[tuple[str, str]]:
    """Plain names of a cell with what is written to each."""
    cell_name, response_name = _plain_names(method, *cell)
    return [
        (
            cell_name,
            message(
                "pmaxtp.plain_cell_what", method=method, cell=cell[0], cell_2=cell[1]
            ),
        ),
        (
            response_name,
            message(
                "pmaxtp.plain_response_what",
                method=method,
                cell=cell[0],
                cell_2=cell[1],
            ),
        ),
    ]


def _check_plain(
    directory: Path,
    *,
    method: Method,
    latitude: float,
    longitude: float,
    cell: tuple[int, int] | None,
    force: bool,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> StorePlan:
    """Plan the plain sync of a point: the two files of its cell, once the cell is known."""
    now = datetime.now(UTC)
    if _cancelled(cancel):
        action = PlanAction("pmaxtp sync", "unverifiable", message("common.cancelled"))
        return StorePlan(
            "obserwator-plan/1", directory, now, (), {}, (action,), cancelled=True
        )
    if cell is not None:
        actions = plain_actions(
            "pmaxtp sync",
            directory,
            _plain_targets(method, cell),
            force=force,
            lines=_LINES,
        )
        return StorePlan("obserwator-plan/1", directory, now, (), {}, tuple(actions))
    # The names come from the indices of the answer, so only the request knows them.
    detail = message(
        "pmaxtp.plain_cell_unknown",
        method=method,
        latitude=latitude,
        longitude=longitude,
        directory=directory,
    )
    if on_notice is not None:
        on_notice(Notice("warning", "source_unverifiable", detail))
    if on_progress is not None:
        on_progress(Progress(1, 1, "cell", "unverifiable", detail))
    return StorePlan(
        "obserwator-plan/1",
        directory,
        now,
        (),
        {},
        (PlanAction("pmaxtp sync", "unverifiable", detail),),
    )


def _sync_plain(
    directory: Path,
    *,
    force: bool,
    latitude: float,
    longitude: float,
    method: Method,
    expected: tuple[int, int] | None,
    given: tuple[int | None, int | None],
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> PMaXTPStoreResult:
    """
    Write the cell of a point as ``<METHOD>/<indX>_<indY>/cell.json`` and ``response.json``.

    The output directory is refused before any request when it is, or lies in,
    a store. The names are known when the caller gave the indices, so a
    conflict of a name then refuses before the request; otherwise they come
    from the answer, which is small and is checked before anything is written
    (DEV-19.6). The directory's ``ATTRIBUTION.txt`` gets the PMAXTP lines
    (ADR-012) and is the last of the written files when it changes.
    """
    refuse_directory(directory)
    noted = plan_attribution(directory, _LINES)
    extra = [] if noted is None else [noted]
    if expected is not None:
        refuse(
            plan_plain(directory, list(_plain_names(method, *expected)), force=force)
            + extra
        )
    if _cancelled(cancel):
        return PMaXTPStoreResult("cancelled", None, given[0], given[1], None)
    response, document, cell = _fetch_cell(latitude, longitude, method, expected)
    names = _plain_names(method, *cell)
    refuse(plan_plain(directory, list(names), force=force) + extra)
    now = datetime.now(UTC)
    result = _result(
        document,
        latitude=latitude,
        longitude=longitude,
        fetched_at=now,
        source="live",
    )
    if _cancelled(cancel):
        return PMaXTPStoreResult("cancelled", None, cell[0], cell[1], None)
    written = []
    # A plain file has no sidecar, so the cell itself says when it was fetched.
    plain = _canonical({**document, "fetched_at": _fetched(now)})
    with Staging(directory) as staging:
        for name, content in zip(names, (plain, response.content), strict=True):
            staged, size, sha256 = staging.write(chunks_of(content))
            target = directory.joinpath(*name.split("/"))
            written.append(staging.commit(staged, target, size, sha256))
    attribution_file = write_attribution(directory, _LINES)
    if attribution_file is not None:
        written.append(attribution_file)
    if on_progress is not None:
        on_progress(
            Progress(
                1,
                1,
                "cell",
                "new",
                message(
                    "pmaxtp.cell_written",
                    cell=cell[0],
                    cell_2=cell[1],
                    directory=directory,
                ),
            )
        )
    if on_notice is not None:
        on_notice(
            Notice(
                "info",
                LICENSE_NOTICE,
                _provider().license_notice(_LINES),
            )
        )
    return PMaXTPStoreResult(
        "new", written[0].path, cell[0], cell[1], result, tuple(written)
    )


def check_pmaxtp(
    root: RootArg | None = None,
    /,
    *,
    output_dir: PathArg | None = None,
    force: bool = False,
    latitude: float,
    longitude: float,
    method: Literal["POT", "AMP"] = "POT",
    ind_x: int | None = None,
    ind_y: int | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> StorePlan:
    """
    Describe the planned PMAXTP sync without any HTTP request or write.

    The endpoint offers no update signal, so freshness is always ``unverifiable``; with
    indices the plan also reports whether the cell already exists locally.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        Raw root (ADR-017) or an open handle of one; None (with no
        ``output_dir``) is the default raw root.
    output_dir : str, os.PathLike or None, optional
        Plain mode: directory the files would be written to. Excludes
        ``root``. The plan lists ``cell.json`` and ``response.json`` of the
        cell as ``write``, ``replace`` or ``conflict`` when the indices are
        given; without them the cell is known only after the request.
    force : bool, optional
        Plain mode: existing files are planned as ``replace`` instead of
        ``conflict``.
    latitude : float
        Latitude of the point within Poland.
    longitude : float
        Longitude of the point within Poland.
    method : {"POT", "AMP"}, optional
        PMAXTP estimation method; default ``"POT"``.
    ind_x : int or None, optional
        Expected grid cell X index; must be given together with ``ind_y``.
    ind_y : int or None, optional
        Expected grid cell Y index; must be given together with ``ind_x``.
    on_progress : ProgressHook or None, optional
        Called once with an ``unverifiable`` progress event.
    on_notice : NoticeHook or None, optional
        Called once with a ``source_unverifiable`` warning.
    cancel : Cancel or None, optional
        Polled once before planning; returning ``True`` yields a cancelled plan.

    Returns
    -------
    StorePlan
        Plan with a single ``PlanAction("pmaxtp sync", "unverifiable", ...)``
        describing the local version, or a plan with ``cancelled=True``.

    Raises
    ------
    ObserwatorValidationError
        If the method, point or cell indices are invalid, or the root path
        contains ``..``.
    ObserwatorStoreError
        If the root is not a supported store or a path contains a symbolic
        link.
    ObserwatorStoreConflictError
        If a stored version of the cell is corrupted.
    """
    target = resolve_target(
        output_dir=output_dir,
        root=root.root if isinstance(root, StoreHandle) else root,
    )
    if target.mode == "plain":
        method = _validate_method(method)
        _validate_poland_coords(latitude, longitude)
        return _check_plain(
            target.path,
            method=method,
            latitude=latitude,
            longitude=longitude,
            cell=_validate_cell(ind_x, ind_y),
            force=force,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
    method = _validate_method(method)
    _validate_poland_coords(latitude, longitude)
    cell = _validate_cell(ind_x, ind_y)
    refused = root_conflict_plan("pmaxtp sync", target.path, kind="raw")
    if refused is not None:
        return refused
    handle = lenient_store(target.path, kind="raw")
    now = datetime.now(UTC)
    if _cancelled(cancel):
        action = PlanAction("pmaxtp sync", "unverifiable", message("common.cancelled"))
        return StorePlan(
            "obserwator-plan/1", handle.root, now, (), {}, (action,), cancelled=True
        )
    if cell is None:
        detail = message(
            "pmaxtp.cell_unknown_without_download",
            method=method,
            latitude=latitude,
            longitude=longitude,
        )
    else:
        current, other = _stored_cell(handle.root, method, *cell)
        if current is not None:
            where = message(
                "pmaxtp.local_version",
                current=current[0].relative_to(handle.root).as_posix(),
            )
        elif other is not None:
            where = message(
                "pmaxtp.other_edition_only",
                edition=IMGW_PMAXTP_EDITION,
                stored=cell_edition(other[1]["extra"]),
                version=other[0].relative_to(handle.root).as_posix(),
            )
        else:
            where = message("pmaxtp.no_local_version")
        detail = message(
            "pmaxtp.cell_cannot_check",
            method=method,
            cell=cell[0],
            cell_2=cell[1],
            where=where,
        )
    if on_notice is not None:
        on_notice(Notice("warning", "source_unverifiable", detail))
    if on_progress is not None:
        on_progress(Progress(1, 1, "cell", "unverifiable", detail))
    return StorePlan(
        schema="obserwator-plan/1",
        root=handle.root,
        checked_at=now,
        items=(),
        series_state={},
        actions=(PlanAction("pmaxtp sync", "unverifiable", detail),),
    )


def sync_pmaxtp(
    root: RootArg | None = None,
    /,
    *,
    output_dir: PathArg | None = None,
    force: bool = False,
    latitude: float,
    longitude: float,
    method: Literal["POT", "AMP"] = "POT",
    ind_x: int | None = None,
    ind_y: int | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> PMaXTPStoreResult:
    """
    Fetch PMAXTP once and store it under the cell indices returned by the API.

    Points in the same cell and method share one version; identical ``cell.json`` is
    ``unchanged`` and writes nothing. Given ``ind_x``/``ind_y`` must match the response
    or nothing is written. The cell and its sidecar name the edition of the atlas; a
    stored cell of another edition stays beside the new version and is never compared
    with it. A new version also keeps the raw API response byte for byte
    as ``response.json``; its SHA-256 and size are recorded in the ``cell.json`` sidecar
    under ``extra.response`` (the version identity remains the ``cell.json`` SHA-256).

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        Raw root (ADR-017) or an open handle of one; None (with no
        ``output_dir``) is the default raw root.
    output_dir : str, os.PathLike or None, optional
        Plain mode: write ``<METHOD>/<indX>_<indY>/cell.json`` and the raw
        ``response.json`` as ordinary files below this directory instead of a
        version. Excludes ``root``. An existing file without ``force`` is a
        ``conflict`` that lists both paths, before the request when the
        indices are given.
    force : bool, optional
        Plain mode: replace existing files. Store mode: nothing to change
        (the endpoint is always asked and a version is never overwritten).
    latitude : float
        Latitude of the requested point within Poland.
    longitude : float
        Longitude of the requested point within Poland.
    method : {"POT", "AMP"}, optional
        PMAXTP estimation method; default ``"POT"``.
    ind_x : int or None, optional
        Expected grid cell X index; must be given together with ``ind_y``.
    ind_y : int or None, optional
        Expected grid cell Y index; must be given together with ``ind_x``.
    on_progress : ProgressHook or None, optional
        Called once with the ``new`` or ``unchanged`` progress event.
    on_notice : NoticeHook or None, optional
        Called with the license notice when a new version is created and with a
        ``leftover_incoming`` warning for every removed staging directory older
        than 24 hours.
    cancel : Cancel or None, optional
        Polled before the request and before writing; returning ``True``
        yields a ``cancelled`` result without writing.

    Returns
    -------
    PMaXTPStoreResult
        ``status`` is ``"new"``, ``"unchanged"`` or ``"cancelled"``;
        ``version`` is the ``cell.json`` path (``None`` when cancelled) and
        ``result`` holds the data for the requested point.

    Raises
    ------
    ObserwatorValidationError
        If the method, point or cell indices are invalid, the given indices
        differ from the API response, the API reports the point outside its
        grid (e.g. Kaliningrad, Lviv, the Baltic Sea), or the root path
        contains ``..``.
    ObserwatorConnectionError
        If the PMAXTP request fails.
    ObserwatorDataError
        If the response is not JSON, reports another error, lacks cell indices
        or centre, or has empty data tables.
    ObserwatorStoreError
        If the root is not a supported store, a path contains a symbolic link
        or the store overlaps a Kartograf store.
    ObserwatorStoreConflictError
        If a stored version is corrupted, the version directory collides with
        different content, or the file system cannot publish atomically.
    """
    method = _validate_method(method)
    _validate_poland_coords(latitude, longitude)
    expected = _validate_cell(ind_x, ind_y)
    target = resolve_target(
        output_dir=output_dir,
        root=root.root if isinstance(root, StoreHandle) else root,
    )
    if target.mode == "plain":
        return _sync_plain(
            target.path,
            force=force,
            latitude=latitude,
            longitude=longitude,
            method=method,
            expected=expected,
            given=(ind_x, ind_y),
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
    handle = prepare_store(target.path, kind="raw")
    if _cancelled(cancel):
        return PMaXTPStoreResult("cancelled", None, ind_x, ind_y, None)
    response, document, cell = _fetch_cell(latitude, longitude, method, expected)
    now = datetime.now(UTC)
    result = _result(
        document,
        latitude=latitude,
        longitude=longitude,
        fetched_at=now,
        source="live",
    )
    if _cancelled(cancel):
        return PMaXTPStoreResult("cancelled", None, cell[0], cell[1], None)
    data = _canonical(document)
    sha = hashlib.sha256(data).hexdigest()
    current, _ = _stored_cell(handle.root, method, *cell)
    if current is not None and current[1]["sha256"] == sha:
        if on_progress is not None:
            on_progress(
                Progress(
                    1,
                    1,
                    "cell",
                    "unchanged",
                    message("pmaxtp.cell_unchanged", cell=cell[0], cell_2=cell[1]),
                )
            )
        return PMaXTPStoreResult(
            "unchanged",
            current[0],
            cell[0],
            cell[1],
            result,
            (version_file(current[0], "unchanged"),),
        )
    label = now.date().isoformat()
    meta = {
        "schema": "obserwator-meta/1",
        "producer": "obserwator",
        "producer_version": __version__,
        "dataset": PMAXTP_DATASET,
        "country": "PL",
        "provider": _provider().id,
        "request": {
            "method": method,
            "ind_x": cell[0],
            "ind_y": cell[1],
            "latitude": latitude,
            "longitude": longitude,
            "url": str(response.url),
        },
        "license": _license(),
        "downloaded_at": _utc(now),
        "sha256": sha,
        "size_bytes": len(data),
        "extra": {
            "version": {"label": label, "label_source": "downloaded"},
            "derived": "pmaxtp",
            "edition": IMGW_PMAXTP_EDITION,
            "response": {
                "name": RESPONSE_FILE,
                "sha256": hashlib.sha256(response.content).hexdigest(),
                "size_bytes": len(response.content),
            },
        },
    }
    path, created = _publish_version(
        handle.root,
        slot=_slot(method, *cell),
        name=CELL_FILE,
        data=data,
        meta=meta,
        label=label,
        on_notice=on_notice,
        attachments={RESPONSE_FILE: response.content},
    )
    status: Literal["new", "unchanged"] = "new" if created else "unchanged"
    if on_progress is not None:
        on_progress(
            Progress(
                1,
                1,
                "cell",
                status,
                message(
                    "pmaxtp.cell_published",
                    cell=cell[0],
                    cell_2=cell[1],
                    name=path.parent.name,
                ),
            )
        )
    if created and on_notice is not None:
        on_notice(
            Notice(
                "info",
                LICENSE_NOTICE,
                _provider().license_notice(_LINES),
            )
        )
    return PMaXTPStoreResult(
        status, path, cell[0], cell[1], result, (version_file(path, status),)
    )


def read_pmaxtp(
    root: RootArg,
    /,
    *,
    ind_x: int,
    ind_y: int,
    method: Literal["POT", "AMP"] = "POT",
    version: PathArg | None = None,
) -> PMaXTPResult:
    """
    Read a stored cell offline; ``version`` selects a version directory or its ``cell.json``.

    ``latitude``/``longitude`` of the result are the cell centre (the stored document keeps
    no requested point), ``edition`` the edition of the atlas and ``fetched_at`` the time
    of the download. Without ``version`` only a cell of the current edition is read; one
    of an earlier edition is read by its ``version``. No network access and no pyarrow
    are needed.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Raw root (ADR-017) or an open handle of one.
    ind_x : int
        Grid cell X index.
    ind_y : int
        Grid cell Y index.
    method : {"POT", "AMP"}, optional
        PMAXTP estimation method; default ``"POT"``.
    version : str, os.PathLike or None, optional
        Version directory or its ``cell.json``, absolute or relative to the
        root; ``None`` reads the current version of the cell, of the atlas's
        current edition.

    Returns
    -------
    PMaXTPResult
        Stored precipitation quantiles located at the cell centre.

    Raises
    ------
    ObserwatorValidationError
        If the method or indices are invalid, ``version`` does not belong to
        the cell, or the root path contains ``..``.
    ObserwatorStoreError
        If the root is not a supported raw root (code ``store_unavailable``;
        ``details.reason`` ``wrong_root`` for a data root), no version of the
        cell (or the given version) is stored (code ``not_found``; with
        ``details.reason`` ``other_edition``, ``details.edition`` and
        ``details.version`` when only an earlier edition is), or a path
        contains a symbolic link.
    ObserwatorStoreConflictError
        If a stored version of the cell is corrupted.
    ObserwatorDataError
        If the ``cell.json`` document is corrupted or inconsistent with its
        path; with code ``io_error`` (``details.path``) if the system cannot
        read a version of the cell.
    """
    handle = lenient_store(root, kind="raw")
    method = _validate_method(method)
    cell = (_validate_index("ind_x", ind_x), _validate_index("ind_y", ind_y))
    slot = _validate_slot(handle.root, _slot(method, *cell))
    if version is None:
        current, other = _stored_cell(handle.root, method, *cell)
        if current is None:
            detail: str = message(
                "pmaxtp.no_stored_pmaxtp_cell",
                method=method,
                cell_x=cell[0],
                cell_y=cell[1],
            )
            details: dict[str, object] = {}
            if other is not None:
                stored = cell_edition(other[1]["extra"])
                relative = other[0].relative_to(handle.root).as_posix()
                detail = f"{detail}: " + message(
                    "pmaxtp.other_edition_only",
                    edition=IMGW_PMAXTP_EDITION,
                    stored=stored,
                    version=relative,
                )
                details = {
                    "reason": "other_edition",
                    "edition": stored,
                    "version": relative,
                }
            raise ObserwatorStoreError(
                detail,
                code="not_found",
                details=details,
                hint=message(
                    "errors.hint_pmaxtp_sync",
                    method=method,
                    cell_x=cell[0],
                    cell_y=cell[1],
                ),
            )
        path, meta = current
    else:
        given = Path(version)
        given = given if given.is_absolute() else handle.root / given
        given = given / CELL_FILE if given.name != CELL_FILE else given
        if given.parent.parent != slot:
            raise ObserwatorValidationError(
                message(
                    "pmaxtp.version_does_not_belong_cell",
                    version=version,
                    method=method,
                    cell_x=cell[0],
                    cell_y=cell[1],
                )
            )
        matches = [entry for entry in _existing(slot, CELL_FILE) if entry[0] == given]
        if not matches:
            raise ObserwatorStoreError(
                message("pmaxtp.no_version_pmaxtp_cell", version=version),
                code="not_found",
            )
        path, meta = matches[0]
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("schema") != CELL_SCHEMA:
            raise ValueError(
                message("pmaxtp.unsupported_schema", schema=document.get("schema"))
            )
        if (document["method"], document["ind_x"], document["ind_y"]) != (
            method,
            *cell,
        ):
            raise ValueError(message("pmaxtp.method_indices_do_not_match"))
        center = document["center"]
        return _result(
            document,
            latitude=float(center["lat"]),
            longitude=float(center["lon"]),
            fetched_at=datetime.fromisoformat(meta["downloaded_at"]),
            source="store",
        )
    except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
        raise ObserwatorDataError(
            message("pmaxtp.corrupt_pmaxtp_cell", path=path, exc=reason(exc))
        ) from exc
    except OSError as exc:
        raise io_error(exc) from exc
