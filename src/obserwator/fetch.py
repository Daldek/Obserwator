"""
Data fetching functions for IMGW public data.

Provides both synchronous and asynchronous versions of all fetch functions.
Data is fetched directly from IMGW servers and returned; nothing is stored in a
root. PMAXTP is read from the raw root or from the answers kept in ``cache_dir`` before
IMGW-PIB is asked (``obserwator._pmaxtp_kept``, ADR-058). Every answer of a source of current data is kept as it came in the capture
spool of ``state_dir`` (`_keep`, ``obserwator.captures``, ADR-030 D7). The paced
requests of a harvest (`PacedSession`: the spacing to a deadline, the backoff and
gzip, ADR-030 D9) are here too.
"""

from __future__ import annotations

import asyncio
import math
import os
import re
import shutil
import socket
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from io import BytesIO
from itertools import count
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast
from urllib.parse import urlencode
from zipfile import BadZipFile, ZipFile

import httpx
from pydantic import ValidationError

from obserwator import _client
from obserwator._client import (
    ARCHIVE_MAX_BYTES,
    BEFORE_RETRY,
    AnswerTooLargeError,
    AsyncClient,
    Client,
    again_after,
)
from obserwator.attribution import (
    attribution,
    dataset_origins,
    days_text,
    fills,
    provider_origin,
    years_text,
)
from obserwator.datasets import (
    ArchiveFile,
    MonthsArg,
    ProviderDescriptor,
    YearsArg,
    archive_files,
    get_dataset,
    get_provider,
)
from obserwator.exceptions import (
    ErrorCode,
    ObserwatorCancelledError,
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorValidationError,
)
from obserwator.messages import message, reason
from obserwator.models import (
    HydroCurrentData,
    MeteoCurrentData,
    PMaXTPData,
    PMaXTPResult,
    SynopData,
    WarningData,
)
from obserwator.output import (
    FileResult,
    Staging,
    plan_attribution,
    plan_plain,
    refuse,
    refuse_directory,
    resolve_target,
    write_attribution,
)
from obserwator.urls import IMGW_PMAXTP_EDITION, build_api_url, build_pmaxtp_url

if TYPE_CHECKING:
    from obserwator.store.types import (
        Cancel,
        DownloadItem,
        DownloadReport,
        NoticeHook,
        PathArg,
        ProgressHook,
        StoreHandle,
        VersionResult,
    )

# Poland coordinate bounds
POLAND_LAT_MIN = 49.0
POLAND_LAT_MAX = 55.0
POLAND_LON_MIN = 14.0
POLAND_LON_MAX = 24.5

DEFAULT_TIMEOUT = 30.0
DOWNLOAD_TIMEOUT = 120.0

UNPUBLISHED = message("common.unpublished")
"""Error text of a candidate file the provider does not publish (HTTP 404/410)."""

_NOT_PUBLISHED = (404, 410)


@dataclass(frozen=True)
class DownloadResult:
    """
    Archive bytes and provenance from a single HTTP GET (or one run's answers).

    ``archive`` names the file the bytes turned out to be when the provider names a
    file by its content: PIG-PIB's readings by the calendar month of their rows
    (ADR-035); None for the file asked. ``file`` is where the bytes were spooled
    instead of ``data`` (then empty): a file of a dataset too large for memory
    (`obserwator.providers.base.ProviderAdapter.large`, CAMELS-PL's release,
    ADR-036), streamed into the raw root's ``.incoming``; None for bytes in ``data``.
    ``extra`` holds what the provider's adapter read of the bytes for the version's
    sidecar (``extra``): Copernicus Marine's record of a platform, the first and last
    day it holds (``{"cmems": {"period": […]}}``, ADR-047); None for nothing.
    """

    data: bytes
    url: str
    etag: str | None
    last_modified: str | None
    content_length: int | None
    archive: ArchiveFile | None = None
    file: Path | None = None
    extra: Mapping[str, object] | None = None


def _content_length(response: httpx.Response) -> int | None:
    """The ``Content-Length`` of an answer; None without one."""
    length = response.headers.get("Content-Length")
    try:
        return int(length) if length is not None else None
    except ValueError as exc:
        raise ObserwatorDataError(
            message("fetch.invalid_content_length_header", length=length)
        ) from exc


def _download_result(
    response: httpx.Response, *, zipped: bool = True
) -> DownloadResult:
    data = response.content
    if zipped:
        try:
            ZipFile(BytesIO(data)).close()
        except BadZipFile as exc:
            raise ObserwatorDataError(
                message("fetch.invalid_zip_archive_from", url=response.url)
            ) from exc
    return DownloadResult(
        data=data,
        url=str(response.url),
        etag=response.headers.get("ETag"),
        last_modified=response.headers.get("Last-Modified"),
        content_length=_content_length(response),
    )


def _json_payload(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise ObserwatorDataError(
            message("fetch.invalid_json_response_from", url=response.url)
        ) from exc


def _source_error(
    exc: httpx.HTTPError, url: str, *, source: str = "IMGW"
) -> ObserwatorConnectionError:
    """
    Map a failed request to a provider's server to ``source_unavailable``.

    Parameters
    ----------
    exc : httpx.HTTPError
        Timeout, network error or HTTP 4xx/5xx status of the request.
    url : str
        Requested URL, reported in ``details["url"]``.
    source : str, optional
        Name of the provider in the message, e.g. ``"ČHMÚ"``.

    Returns
    -------
    ObserwatorConnectionError
        Error with ``details`` ``url``, ``reason`` (``timeout``, ``too_large``,
        ``network`` or ``http_status``) and, for an HTTP status, ``status``.
    """
    if isinstance(exc, httpx.TimeoutException):
        return ObserwatorConnectionError(
            message("fetch.timeout_waiting_server", source=source, url=url),
            details={"url": url, "reason": "timeout"},
        )
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return ObserwatorConnectionError(
            message(
                "fetch.server_returned_http", source=source, status=status, url=url
            ),
            details={"url": url, "reason": "http_status", "status": status},
        )
    return ObserwatorConnectionError(
        message(
            "fetch.connection_error_server", source=source, exc=reason(exc), url=url
        ),
        details={
            "url": url,
            "reason": "too_large"
            if isinstance(exc, AnswerTooLargeError)
            else "network",
        },
    )


def _keep(response: httpx.Response) -> None:
    """
    Keep an answer in the capture spool when it is one of a capture dataset (ADR-030 D3).

    Every request path of the library hands each read answer here before checking
    it, so an answer of a source of current data is kept whatever its status;
    anything else (an archive, a station list) is left alone. A failure is one
    warning record, never an error of the request (ADR-030 D7).
    """
    from obserwator.captures import keep_response

    keep_response(response)


def _get(
    url: str,
    *,
    timeout: float,
    headers: Mapping[str, str] | None = None,
    source: str = "IMGW",
) -> httpx.Response:
    """GET a URL of the ``source`` provider; failures become ``source_unavailable``."""
    try:
        with Client(timeout=timeout) as client:
            response = client.get(url, headers=headers)
            _keep(response)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise _source_error(exc, url, source=source) from exc
    return response


async def _get_async(
    url: str,
    *,
    timeout: float,
    headers: Mapping[str, str] | None = None,
    source: str = "IMGW",
    before_retry: Callable[[], None] | None = None,
) -> httpx.Response:
    """Async twin of `_get`; ``before_retry`` is a provider's pause before a retry."""
    try:
        async with AsyncClient(timeout=timeout) as client:
            response = await client.get(
                url, headers=headers, extensions={BEFORE_RETRY: before_retry}
            )
            await asyncio.to_thread(_keep, response)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise _source_error(exc, url, source=source) from exc
    return response


_NO_DATA_KEYS = frozenset({"status", "message"})
"""Keys of the IMGW API answer meaning "no data" (e.g. no meteo warnings)."""


def _records[T](
    payload: object, url: str, parse: Callable[[dict[str, Any]], T]
) -> list[T]:
    """
    Parse the records of an IMGW API answer.

    A single object is one record; ``null`` and an object with only
    ``status``/``message`` (e.g. ``{"message": "Brak ostrzeżeń ..."}``) mean
    no records.

    Parameters
    ----------
    payload : object
        Decoded JSON body.
    url : str
        Requested URL, quoted in error messages.
    parse : callable
        Parser of one record.

    Returns
    -------
    list
        Parsed records in API order.

    Raises
    ------
    ObserwatorDataError
        If the body is not a list of objects or a record cannot be parsed.
    """
    if payload is None or (
        isinstance(payload, dict) and payload.keys() <= _NO_DATA_KEYS
    ):
        return []
    items = [payload] if isinstance(payload, dict) else payload
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ObserwatorDataError(
            message("fetch.unexpected_response_from_list_objects", url=url)
        )
    try:
        return [parse(cast(dict[str, Any], item)) for item in items]
    except (ValidationError, TypeError, ValueError) as exc:
        raise ObserwatorDataError(
            message("fetch.invalid_record_response_from", url=url, exc=reason(exc))
        ) from exc


def _validate_poland_coords(latitude: float, longitude: float) -> None:
    """Validate that coordinates are numbers within the Poland bounds box."""
    for option, name, value, low, high in (
        (
            "latitude",
            message("fetch.latitude"),
            latitude,
            POLAND_LAT_MIN,
            POLAND_LAT_MAX,
        ),
        (
            "longitude",
            message("fetch.longitude"),
            longitude,
            POLAND_LON_MIN,
            POLAND_LON_MAX,
        ),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not low <= value <= high
        ):
            details: dict[str, object] = {
                "option": option,
                "reason": "out_of_range",
                "minimum": low,
                "maximum": high,
            }
            if isinstance(value, int | float | str):
                details["value"] = value
            raise ObserwatorValidationError(
                message(
                    "fetch.outside_poland", name=name, value=value, low=low, high=high
                ),
                details=details,
            )


# ============================================================================
# PMAXTP (maximum precipitation of a given duration and probability of exceedance)
# ============================================================================

_PMAXTP_OUTSIDE_GRID = (
    "wskazanego punktu",
    "poza obszarem",
    "undefined: lat",
)
"""Fragments of the PMAXTP API ``error`` texts for a point outside its grid."""


def _check_pmaxtp_payload(payload: object, latitude: float, longitude: float) -> None:
    """
    Reject a PMAXTP response body that reports an error instead of data.

    For points inside the coordinate box but outside its grid (e.g.
    Kaliningrad, Lviv, the Baltic Sea) the API answers HTTP 200 with empty
    ``data`` and ``"error": "Brak danych dla wskazanego punktu"`` (earlier
    ``"Brak pliku, pradopodobnie poza obszarem PL"`` and ``"undefined: lat …,
    lon: …, type: KS"``).

    Parameters
    ----------
    payload : object
        Decoded JSON body of the PMAXTP API.
    latitude : float
        Requested latitude, quoted in the message.
    longitude : float
        Requested longitude, quoted in the message.

    Raises
    ------
    ObserwatorValidationError
        If the API reports that the point lies outside the PMAXTP grid.
    ObserwatorDataError
        If the API reports any other error.
    """
    if not isinstance(payload, dict) or not payload.get("error"):
        return
    error = str(payload["error"])
    if any(marker in error.lower() for marker in _PMAXTP_OUTSIDE_GRID):
        raise ObserwatorValidationError(
            message(
                "fetch.point_lies_outside_pmaxtp_grid",
                latitude=latitude,
                longitude=longitude,
                error=error,
            )
        )
    raise ObserwatorDataError(message("fetch.pmaxtp_api_returned_error", error=error))


def _pmaxtp_result(
    raw_data: object,
    method: Literal["POT", "AMP"],
    latitude: float,
    longitude: float,
) -> PMaXTPResult:
    """Validate a PMAXTP response body and build the public result."""
    _check_pmaxtp_payload(raw_data, latitude, longitude)
    try:
        result = PMaXTPResult(
            method=method,
            latitude=latitude,
            longitude=longitude,
            data=PMaXTPData.from_api_response(cast(dict[str, Any], raw_data)),
            edition=IMGW_PMAXTP_EDITION,
            fetched_at=f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
            source="live",
        )
    except (ValidationError, AttributeError, TypeError, ValueError) as exc:
        raise ObserwatorDataError(
            message("fetch.invalid_pmaxtp_response", exc=reason(exc))
        ) from exc
    if not result.data.ks:
        raise ObserwatorDataError(message("fetch.pmaxtp_response_has_no_data"))
    return result


def fetch_pmaxtp(
    latitude: float,
    longitude: float,
    *,
    method: Literal["POT", "AMP"] = "POT",
    timeout: float = DEFAULT_TIMEOUT,
    validate_coords: bool = True,
    on_notice: NoticeHook | None = None,
) -> PMaXTPResult:
    """
    PMAXTP data of a point: IMGW-PIB's maximum precipitation.

    PMAXTP („maksymalne opady o określonym czasie trwania i prawdopodobieństwie
    przewyższenia”, the PMAXTP project of IMGW-PIB, ed. B. Ozga-Zieliński, 2022)
    gives precipitation quantiles for 16 durations and 27 probabilities of
    exceedance, for design storms and hydrological modelling. It is not the
    probable maximum precipitation (PMP) of WMO-No. 1045, an upper bound of
    precipitation rather than a quantile. The answer is the cell of IMGW-PIB's
    grid that holds the point, interpolated by kriging from the estimates at
    100 stations; IMGW-PIB's own answer for one of those stations may differ at
    the same place. The values are of the atlas IMGW-PIB's page shows, made from
    the series of 1996-2025 (``edition``); the atlas of 1986-2015 is not asked.

    The values come from the first of (``source``): the cell in the default raw root,
    stored by `sync_pmaxtp` (``store``); an answer of the same cell kept in
    ``cache_dir`` for less than 30 days (``kept``); IMGW-PIB (``live``), whose answer is
    then kept. When IMGW-PIB does not answer, an older kept one is given with a
    ``kept_answer`` notice. ``fetched_at`` is always the time IMGW-PIB gave the values;
    `sync_pmaxtp` asks IMGW-PIB every time.

    Parameters
    ----------
    latitude : float
        Latitude in decimal degrees (Poland: 49-55).
    longitude : float
        Longitude in decimal degrees (Poland: 14-24.5).
    method : {"POT", "AMP"}, optional
        Sample of the model: "POT" (Peak Over Threshold, the default) or
        "AMP" (Annual Max Precipitation). IMGW-PIB recommends POT for
        probabilities of 50 % and more (e.g. drainage design, where the result
        lies on the safe side) and holds both equivalent below 50 % (the
        monograph, p. 23).
    timeout : float, optional
        Request timeout in seconds.
    validate_coords : bool, optional
        Whether to validate coordinates are within Poland.
    on_notice : NoticeHook or None, optional
        Called with a warning: ``kept_answer`` (IMGW-PIB did not answer; the date of
        the answer given in its place) or ``store_unreadable`` (the raw root could not
        be read and was passed over).

    Returns
    -------
    PMaXTPResult
        Precipitation data including ks (quantiles [mm]), sg (upper
        confidence bounds [mm]) and rb (estimation errors [mm]), with the
        ``edition`` of the atlas, ``fetched_at`` and ``source``.

    Raises
    ------
    ObserwatorValidationError
        If the method is unknown, coordinates are outside the Poland bounds
        or the API reports the point outside its grid (e.g. Kaliningrad,
        Lviv, the Baltic Sea).
    ObserwatorConnectionError
        If the IMGW server cannot be reached or answers with an HTTP error and no
        answer of the cell is kept (``details`` ``url``, ``reason`` and, for HTTP
        errors, ``status``).
    ObserwatorDataError
        If response parsing fails, the API reports another error or the
        response has no quantile table, and no answer of the cell is kept.

    Examples
    --------
    >>> result = fetch_pmaxtp(52.23, 21.01, method="POT")
    >>> precip_15min_p50 = result.data.get_precipitation(15, 50)
    >>> print(f"15-min precipitation, p=50%: {precip_15min_p50} mm")

    Notes
    -----
    Durations [min]: 5, 10, 15, 30, 45, 60, 90, 120, 180, 360, 720, 1080, 1440,
    2160, 2880, 4320. Probabilities [%]: 0.01, 0.02, 0.03, 0.05, 0.1, 0.2, 0.3,
    0.5, 1, 2, 3, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98, 98.5, 99, 99.5,
    99.9. `PMaXTPData.get_precipitation` takes a probability as a number (``0.01``,
    ``50``) and refuses a number that is not in this list. IMGW-PIB's page shows the
    probabilities from 0.1 % up; the rarer ones, which its API still gives, may break
    the order (a rarer rain smaller than a more frequent one).
    """
    if validate_coords:
        _validate_poland_coords(latitude, longitude)
    url = build_pmaxtp_url(latitude, longitude, method=method)
    from obserwator import _pmaxtp_kept as answers

    found = answers.near(latitude, longitude, method, on_notice=on_notice)
    if found is not None:
        return found
    try:
        payload = _json_payload(_get(url, timeout=timeout))
        result = _pmaxtp_result(payload, method, latitude, longitude)
    except (ObserwatorConnectionError, ObserwatorDataError) as exc:
        return answers.instead(exc, latitude, longitude, method, on_notice=on_notice)
    answers.keep(payload, result, method)
    return result


async def fetch_pmaxtp_async(
    latitude: float,
    longitude: float,
    *,
    method: Literal["POT", "AMP"] = "POT",
    timeout: float = DEFAULT_TIMEOUT,
    validate_coords: bool = True,
    on_notice: NoticeHook | None = None,
) -> PMaXTPResult:
    """
    Async version of `fetch_pmaxtp`, with identical arguments and result.

    See `fetch_pmaxtp` for full documentation.
    """
    if validate_coords:
        _validate_poland_coords(latitude, longitude)
    url = build_pmaxtp_url(latitude, longitude, method=method)
    from obserwator import _pmaxtp_kept as answers

    found = await asyncio.to_thread(
        answers.near, latitude, longitude, method, on_notice=on_notice
    )
    if found is not None:
        return found
    try:
        payload = _json_payload(await _get_async(url, timeout=timeout))
        result = _pmaxtp_result(payload, method, latitude, longitude)
    except (ObserwatorConnectionError, ObserwatorDataError) as exc:
        return await asyncio.to_thread(
            answers.instead, exc, latitude, longitude, method, on_notice=on_notice
        )
    await asyncio.to_thread(answers.keep, payload, result, method)
    return result


# ============================================================================
# Real-time data (hydro, meteo, synop, warnings)
# ============================================================================


def fetch_hydro_current(
    *,
    station: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[HydroCurrentData]:
    """
    Fetch current hydrological data from IMGW API.

    Data includes water level, flow, water temperature and the station
    location for monitoring stations.

    Parameters
    ----------
    station : str or None, optional
        Station code; None returns data for all stations.
    timeout : float, optional
        Request timeout in seconds.

    Returns
    -------
    list of HydroCurrentData
        Current measurements for the requested stations.

    Raises
    ------
    ObserwatorConnectionError
        If the IMGW server cannot be reached or answers with an HTTP error,
        including 404 for an unknown station (``details`` ``url``,
        ``reason`` and, for HTTP errors, ``status``).
    ObserwatorDataError
        If the response is not a list of valid records.

    Examples
    --------
    >>> stations = fetch_hydro_current()
    >>> klodzko = fetch_hydro_current(station="150160180")
    >>> print(f"Water level: {klodzko[0].water_level_cm} cm")
    """
    url = build_api_url("hydro", station=station)
    payload = _json_payload(_get(url, timeout=timeout))
    return _records(payload, url, HydroCurrentData.from_api_response)


async def fetch_hydro_current_async(
    *,
    station: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[HydroCurrentData]:
    """
    Async version of `fetch_hydro_current`, with identical arguments and result.

    See `fetch_hydro_current` for full documentation.
    """
    url = build_api_url("hydro", station=station)
    payload = _json_payload(await _get_async(url, timeout=timeout))
    return _records(payload, url, HydroCurrentData.from_api_response)


def fetch_meteo_current(
    *,
    station: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[MeteoCurrentData]:
    """
    Fetch current data of automatic meteorological stations from IMGW API.

    Data includes air temperature, mean wind speed, relative humidity,
    10-minute precipitation and the station location.

    Parameters
    ----------
    station : str or None, optional
        Station code; None returns data for all stations.
    timeout : float, optional
        Request timeout in seconds.

    Returns
    -------
    list of MeteoCurrentData
        Current measurements; a value the station does not report is None.

    Raises
    ------
    ObserwatorConnectionError
        If the IMGW server cannot be reached or answers with an HTTP error,
        including 404 for an unknown station (``details`` ``url``,
        ``reason`` and, for HTTP errors, ``status``).
    ObserwatorDataError
        If the response is not a list of valid records.

    Examples
    --------
    >>> [pszczyna] = fetch_meteo_current(station="249180010")
    >>> print(f"Air temperature: {pszczyna.air_temp_c} C")
    """
    url = build_api_url("meteo", station=station)
    payload = _json_payload(_get(url, timeout=timeout))
    return _records(payload, url, MeteoCurrentData.from_api_response)


async def fetch_meteo_current_async(
    *,
    station: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[MeteoCurrentData]:
    """
    Async version of `fetch_meteo_current`, with identical arguments and result.

    See `fetch_meteo_current` for full documentation.
    """
    url = build_api_url("meteo", station=station)
    payload = _json_payload(await _get_async(url, timeout=timeout))
    return _records(payload, url, MeteoCurrentData.from_api_response)


def _filter_synop(
    records: list[SynopData], station_name: str | None
) -> list[SynopData]:
    """Records whose station name contains ``station_name`` (case-insensitive)."""
    if not station_name:
        return records
    wanted = station_name.casefold()
    return [record for record in records if wanted in record.station_name.casefold()]


def fetch_synop(
    *,
    station: str | None = None,
    station_name: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[SynopData]:
    """
    Fetch current synoptic data from IMGW API.

    Synoptic data includes temperature, wind, humidity, precipitation, etc.

    Parameters
    ----------
    station : str or None, optional
        Synoptic station code (e.g. ``"12375"``); requests only that station.
    station_name : str or None, optional
        Case-insensitive fragment of the station name, filtered locally.
    timeout : float, optional
        Request timeout in seconds.

    Returns
    -------
    list of SynopData
        Current synoptic measurements for the requested stations.

    Raises
    ------
    ObserwatorConnectionError
        If the IMGW server cannot be reached or answers with an HTTP error,
        including 404 for an unknown station (``details`` ``url``,
        ``reason`` and, for HTTP errors, ``status``).
    ObserwatorDataError
        If the response is not a list of valid records.

    Examples
    --------
    >>> stations = fetch_synop()
    >>> warszawa = fetch_synop(station_name="Warszawa")
    """
    url = build_api_url("synop", station=station)
    payload = _json_payload(_get(url, timeout=timeout))
    return _filter_synop(
        _records(payload, url, SynopData.from_api_response), station_name
    )


async def fetch_synop_async(
    *,
    station: str | None = None,
    station_name: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[SynopData]:
    """
    Async version of `fetch_synop`, with identical arguments and result.

    See `fetch_synop` for full documentation.
    """
    url = build_api_url("synop", station=station)
    payload = _json_payload(await _get_async(url, timeout=timeout))
    return _filter_synop(
        _records(payload, url, SynopData.from_api_response), station_name
    )


_WARNING_KINDS: tuple[Literal["hydro", "meteo"], ...] = ("hydro", "meteo")


def _warning_sources(
    kind: Literal["hydro", "meteo"] | None,
) -> list[tuple[Literal["hydro", "meteo"], str]]:
    """Warning families to fetch with their endpoint URLs, hydro first."""
    if kind is not None and kind not in _WARNING_KINDS:
        raise ObserwatorValidationError(
            message("fetch.unknown_kind_warnings_allowed_hydro", kind=kind),
            details={"option": "kind", "allowed": list(_WARNING_KINDS)},
        )
    kinds = _WARNING_KINDS if kind is None else (kind,)
    return [(family, build_api_url(f"warnings{family}")) for family in kinds]


def _warning_parser(
    kind: Literal["hydro", "meteo"],
) -> Callable[[dict[str, Any]], WarningData]:
    return lambda record: WarningData.from_api_response(record, kind=kind)


def fetch_warnings(
    *,
    kind: Literal["hydro", "meteo"] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[WarningData]:
    """
    Fetch current hydrological and/or meteorological warnings from IMGW.

    Parameters
    ----------
    kind : {"hydro", "meteo"} or None, optional
        Warning family; None fetches both (hydro warnings first).
    timeout : float, optional
        Request timeout in seconds.

    Returns
    -------
    list of WarningData
        Active warnings, each with its family in ``kind``. Empty list if
        there are none.

    Raises
    ------
    ObserwatorValidationError
        If ``kind`` is not ``"hydro"``, ``"meteo"`` or None.
    ObserwatorConnectionError
        If an IMGW server cannot be reached or answers with an HTTP error
        (``details`` ``url``, ``reason`` and, for HTTP errors, ``status``).
    ObserwatorDataError
        If a response is not a list of valid records.

    Examples
    --------
    >>> for warning in fetch_warnings():
    ...     print(f"{warning.kind} {warning.level}: {warning.event}")
    """
    result: list[WarningData] = []
    for family, url in _warning_sources(kind):
        payload = _json_payload(_get(url, timeout=timeout))
        result.extend(_records(payload, url, _warning_parser(family)))
    return result


async def fetch_warnings_async(
    *,
    kind: Literal["hydro", "meteo"] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[WarningData]:
    """
    Async version of `fetch_warnings`, with identical arguments and result.

    See `fetch_warnings` for full documentation.
    """
    result: list[WarningData] = []
    for family, url in _warning_sources(kind):
        payload = _json_payload(await _get_async(url, timeout=timeout))
        result.extend(_records(payload, url, _warning_parser(family)))
    return result


# ============================================================================
# Archive data download
# ============================================================================


def _archive_slot(archive: ArchiveFile) -> str:
    """
    Return the slot of an IMGW archive or station list file.

    Parameters
    ----------
    archive : ArchiveFile
        File from the dataset registry.

    Returns
    -------
    str
        ``archive:<dataset key>:<server_path without the dataset server_dir>``,
        e.g. ``archive:pl.imgw.hydro_daily:2024/codz_2024.zip``.
    """
    server_dir = get_dataset(archive.dataset).server_dir
    selector = archive.server_path.removeprefix(f"{server_dir}/")
    return f"archive:{archive.dataset}:{selector}"


def _single_archive(
    files: tuple[ArchiveFile, ...], *, option: Literal["month", "param"]
) -> ArchiveFile:
    """Return the only archive selected by 2.1.1 download arguments."""
    if len(files) == 1:
        return files[0]
    if option == "param":
        text = message("fetch.archive_needs_parameter_t_q", dataset=files[0].dataset)
    else:
        text = message(
            "fetch.archive_published_monthly_files_give",
            dataset=files[0].dataset,
            year=files[0].year,
        )
    raise ObserwatorValidationError(text, details={"option": option})


def _legacy_year(year: object) -> int:
    if isinstance(year, bool) or not isinstance(year, int):
        raise ObserwatorValidationError(
            message("fetch.year_must_integer", year=year),
            details={"option": "year", "value": str(year)},
        )
    return year


def _hydro_archive(
    interval: str, year: int, month: int | None, param: str | None
) -> ArchiveFile:
    """Registry archive of the 2.1.1 `download_hydro_data` arguments."""
    year = _legacy_year(year)
    if interval == "dobowe" and month == 13:
        return archive_files("pl.imgw.hydro_phenomena", years=year)[0]
    descriptor = get_dataset(f"hydro/{interval}")
    semiannual = descriptor.key == "pl.imgw.hydro_semiannual"
    files = archive_files(
        descriptor.key,
        years=year,
        months=month,
        params=[cast(Literal["H", "Q", "T"], param)] if semiannual and param else None,
    )
    return _single_archive(files, option="param" if semiannual else "month")


def _meteo_archive(
    interval: str, subtype: str, year: int, month: int | None
) -> ArchiveFile:
    """Registry archive of the 2.1.1 `download_meteo_data` arguments."""
    year = _legacy_year(year)
    descriptor = get_dataset(f"meteo/{interval}/{subtype}")
    files = archive_files(descriptor.key, years=year, months=month)
    return _single_archive(files, option="month")


def _archive_response(
    client: httpx.Client, url: str, *, source: str = "IMGW", zipped: bool = True
) -> DownloadResult:
    """
    GET one source file; HTTP failures become ``source_unavailable``.

    Parameters
    ----------
    client : httpx.Client
        Client of the download.
    url : str
        URL of the file.
    source : str, optional
        Name of the provider in error messages.
    zipped : bool, optional
        Whether the bytes must form a ZIP archive (IMGW-PIB); per-station
        ČHMÚ files (JSON, CSV) are taken as they are.

    Returns
    -------
    DownloadResult
        Original bytes and response headers.

    Raises
    ------
    ObserwatorConnectionError
        If the request fails (``details`` ``url``, ``reason`` and, for an
        HTTP error, ``status``).
    ObserwatorDataError
        If ``zipped`` bytes are no ZIP archive or ``Content-Length`` is
        invalid.
    """
    try:
        response = client.get(url)
        _keep(response)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise _source_error(exc, url, source=source) from exc
    return _download_result(response, zipped=zipped)


async def _archive_response_async(
    client: httpx.AsyncClient, url: str
) -> DownloadResult:
    """Async twin of `_archive_response`."""
    try:
        response = await client.get(url)
        await asyncio.to_thread(_keep, response)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise _source_error(exc, url) from exc
    return _download_result(response)


def download_hydro_data(
    interval: Literal["dobowe", "miesieczne", "polroczne_i_roczne"],
    year: int,
    month: int | None = None,
    param: Literal["T", "Q", "H"] | None = None,
    *,
    timeout: float = DOWNLOAD_TIMEOUT,
) -> DownloadResult:
    """
    Download one hydrological archive as ZIP bytes.

    The file is resolved through the dataset registry (`archive_files`): the
    interval is the legacy alias ``hydro/<interval>`` and ``dobowe`` with
    ``month=13`` selects ``pl.imgw.hydro_phenomena`` (``zjaw_<year>.zip``).
    Use `parse_zip_file` to extract and parse the data.

    Parameters
    ----------
    interval : {"dobowe", "miesieczne", "polroczne_i_roczne"}
        Data interval: daily, monthly or semi-annual/annual.
    year : int
        Hydrological year (from 1951).
    month : int or None, optional
        Hydrological month 1-12 (1 = November), required for daily data
        before 2023; 13 selects the daily phenomena archive.
    param : {"T", "Q", "H"} or None, optional
        Parameter of semi-annual data, required there: "T" (temperature),
        "Q" (flow) or "H" (water level).
    timeout : float, optional
        Request timeout in seconds.

    Returns
    -------
    DownloadResult
        Original ZIP bytes and response headers.

    Raises
    ------
    ObserwatorValidationError
        If the interval is unknown, the year or month is invalid, or a
        required month or parameter is missing (``details["option"]``).
    ObserwatorConnectionError
        If the download fails (``source_unavailable``; ``details`` ``url``,
        ``reason`` and, for HTTP errors, ``status``).
    ObserwatorDataError
        If the downloaded data is not a ZIP archive.

    Examples
    --------
    >>> response = download_hydro_data("dobowe", 2023)
    >>> from obserwator import parse_zip_file
    >>> for station, record in parse_zip_file(response.data, "dobowe"):
    ...     print(f"{station.station_name}: {record.water_level_cm} cm")
    """
    archive = _hydro_archive(interval, year, month, param)
    with Client(
        timeout=timeout,
        follow_redirects=True,
        answer_max_bytes=ARCHIVE_MAX_BYTES,
        answer_seconds=None,
    ) as client:
        return _archive_response(client, archive.url)


async def download_hydro_data_async(
    interval: Literal["dobowe", "miesieczne", "polroczne_i_roczne"],
    year: int,
    month: int | None = None,
    param: Literal["T", "Q", "H"] | None = None,
    *,
    timeout: float = DOWNLOAD_TIMEOUT,
) -> DownloadResult:
    """
    Async version of `download_hydro_data`, with identical arguments and result.

    See `download_hydro_data` for full documentation.
    """
    archive = _hydro_archive(interval, year, month, param)
    async with AsyncClient(
        timeout=timeout,
        follow_redirects=True,
        answer_max_bytes=ARCHIVE_MAX_BYTES,
        answer_seconds=None,
    ) as client:
        return await _archive_response_async(client, archive.url)


def download_meteo_data(
    interval: Literal["dobowe", "miesieczne", "terminowe"],
    subtype: Literal["klimat", "opad", "synop"],
    year: int,
    month: int | None = None,
    *,
    timeout: float = DOWNLOAD_TIMEOUT,
) -> DownloadResult:
    """
    Download one meteorological archive as ZIP bytes.

    The file is resolved through the dataset registry (`archive_files`) from
    the legacy alias ``meteo/<interval>/<subtype>``; a monthly archive covers
    the whole folder (five years until 2000) containing ``year``.

    Parameters
    ----------
    interval : {"dobowe", "miesieczne", "terminowe"}
        Data interval: daily, monthly or hourly.
    subtype : {"klimat", "opad", "synop"}
        Data subtype: climate, precipitation or synoptic.
    year : int
        Calendar year.
    month : int or None, optional
        Month 1-12, required for daily and hourly data from 2001; for synop it
        names the monthly file of the whole country that IMGW-PIB publishes
        for the running year (the closed years are per-station archives, see
        `download_archives`).
    timeout : float, optional
        Request timeout in seconds.

    Returns
    -------
    DownloadResult
        Original ZIP bytes and response headers.

    Raises
    ------
    ObserwatorValidationError
        If the combination is not published as a single archive (hourly
        precipitation; ``details["reason"]``), synop is asked for without a
        month, the year or month is invalid, or a required month is missing.
    ObserwatorConnectionError
        If the download fails (``source_unavailable``; ``details`` ``url``,
        ``reason`` and, for HTTP errors, ``status``).
    ObserwatorDataError
        If the downloaded data is not a ZIP archive.

    Examples
    --------
    >>> response = download_meteo_data("miesieczne", "opad", 2023)
    >>> response.data[:2]
    b'PK'
    """
    archive = _meteo_archive(interval, subtype, year, month)
    with Client(
        timeout=timeout,
        follow_redirects=True,
        answer_max_bytes=ARCHIVE_MAX_BYTES,
        answer_seconds=None,
    ) as client:
        return _archive_response(client, archive.url)


async def download_meteo_data_async(
    interval: Literal["dobowe", "miesieczne", "terminowe"],
    subtype: Literal["klimat", "opad", "synop"],
    year: int,
    month: int | None = None,
    *,
    timeout: float = DOWNLOAD_TIMEOUT,
) -> DownloadResult:
    """
    Async version of `download_meteo_data`, with identical arguments and result.

    See `download_meteo_data` for full documentation.
    """
    archive = _meteo_archive(interval, subtype, year, month)
    async with AsyncClient(
        timeout=timeout,
        follow_redirects=True,
        answer_max_bytes=ARCHIVE_MAX_BYTES,
        answer_seconds=None,
    ) as client:
        return await _archive_response_async(client, archive.url)


_STREAM_CHUNK = 1 << 16
"""Size of the pieces a plain download is read, hashed and written in."""


def _origin(archive: ArchiveFile) -> tuple[ProviderDescriptor, bool]:
    """Provider of an archive and whether its files are per station (ČHMÚ)."""
    descriptor = get_dataset(archive.dataset)
    return get_provider(descriptor.provider), descriptor.archive_scope != "country"


def _server(archive: ArchiveFile) -> str:
    """
    The server's name in the texts of a failed download of an archive.

    The provider's short name for a file of one station, its adapter's
    ``server_name`` for a file of the whole country (``IMGW``, as 3.0.0 wrote).
    """
    provider, per_station = _origin(archive)
    return provider.short_name if per_station else provider.adapter.server_name


def _zipped(archive: ArchiveFile) -> bool:
    """Whether the bytes of an archive must form a ZIP archive (by its name)."""
    return archive.server_path.lower().endswith(".zip")


def _by_runs(archive: ArchiveFile) -> bool:
    """
    Whether an archive is the file a service publishes now, made by its adapter's run.

    PIG-PIB's tables (check scope ``publication``, ADR-035): the pages of one run of
    ArcGIS queries in Obserwator's container of answers (`ProviderAdapter.download`),
    never one GET.
    """
    descriptor = get_dataset(archive.dataset)
    adapter = get_provider(descriptor.provider).adapter
    return adapter.check_scope(descriptor) == "publication"


def _large(archive: ArchiveFile) -> bool:
    """
    Whether an archive is a file too large for memory (`ProviderAdapter.large`).

    CAMELS-PL's release (ADR-036): its download streams into a file, which its adapter
    checks (`ProviderAdapter.verify_file`) before anything of it is written.
    """
    return archive.dataset in _origin(archive)[0].adapter.large


def _run_response(
    client: httpx.Client,
    archive: ArchiveFile,
    *,
    cancel: Cancel | None,
    runs: dict[str, DownloadResult | ObserwatorError],
) -> DownloadResult:
    """
    The bytes of the file a service publishes now: its adapter's run (`_by_runs`).

    One run per dataset and download: ``runs`` keeps each dataset's result (or the
    failure), so the other candidate files of the dataset (the months of a year of
    PIG-PIB's readings) ask nothing more.

    Raises
    ------
    ObserwatorConnectionError
        ``source_unavailable``: the run failed, or (``details.reason``
        ``other_file``) the service publishes another file now (PIG-PIB's readings
        of another month than the one asked).
    ObserwatorDataError
        If the run's answers cannot be read.
    ObserwatorCancelledError
        If ``cancel`` stops the run.
    """
    if archive.dataset not in runs:
        descriptor = get_dataset(archive.dataset)
        try:
            runs[archive.dataset] = get_provider(descriptor.provider).adapter.download(
                archive, client=client, cancel=cancel
            )
        except ObserwatorCancelledError:
            raise
        except ObserwatorError as exc:
            runs[archive.dataset] = exc
    response = runs[archive.dataset]
    if isinstance(response, ObserwatorError):
        raise response
    named = response.archive
    if named is not None and named.server_path != archive.server_path:
        raise ObserwatorConnectionError(
            message(
                "fetch.other_file_published",
                asked=archive.server_path,
                published=named.server_path,
            ),
            details={
                "url": archive.url,
                "reason": "other_file",
                "published": named.server_path,
            },
        )
    return response


def _archive_years(archive: ArchiveFile, fallback: int) -> tuple[int, ...]:
    """The years of an archive's data: of its period, else its year, else ``fallback``."""
    if archive.period_start is not None and archive.period_end is not None:
        return tuple(range(archive.period_start.year, archive.period_end.year + 1))
    return (fallback if archive.year is None else archive.year,)


def _filling(
    files: Iterable[ArchiveFile], day: date
) -> tuple[str | None, str | None, str | None]:
    """
    What fills the formulas of files written on ``day``: W's period and date, L's release.

    PIG-PIB's W (ADR-035): the years of the files whose formula is W and the day, else
    None and None; CAMELS-PL's L (ADR-036): the release of the first file whose
    formula is L and that is a supported release, else None.
    """
    years: set[int] = set()
    release: str | None = None
    for archive in files:
        kind = fills(get_dataset(archive.dataset).license.attribution)
        if kind == "W":
            years.update(_archive_years(archive, day.year))
        elif kind == "L" and release is None:
            release = _origin(archive)[0].adapter.release(archive)
    if not years:
        return None, None, release
    return years_text(years), days_text((day,)), release


def _download_files(
    dataset: str,
    /,
    *,
    years: YearsArg | None,
    months: MonthsArg | None,
    params: Iterable[Literal["H", "Q", "T"]] | None,
    stations: Iterable[str] | None,
    release: str | None = None,
    index: bool = True,
    timeout: float = DEFAULT_TIMEOUT,
) -> tuple[ArchiveFile, ...]:
    """
    Files of a download: `archive_files`, or the server's index of a dataset named there.

    With ``index=False`` the selection of an indexed dataset is only checked
    (offline) and no file is returned. ``release`` goes to `archive_files`, which
    refuses it for a dataset not published as releases (an indexed one included).
    """
    descriptor = get_dataset(dataset)
    adapter = get_provider(descriptor.provider).adapter
    if release is not None or not adapter.indexed(descriptor):
        return archive_files(
            dataset,
            years=years,
            months=months,
            params=params,
            stations=stations,
            release=release,
        )
    return adapter.index_files(
        descriptor,
        years=years,
        params=params,
        stations=stations,
        index=index,
        timeout=timeout,
    )


def _whole[T](attempt: Callable[[], T], *, cancel: Cancel | None = None) -> T:
    """
    What ``attempt`` makes of a streamed file, asked for again from its start.

    A stream lost on the way is a request that failed: it is sent again as every other
    (`obserwator._client.again_after`). ``attempt`` leaves nothing of a lost one.

    Raises
    ------
    httpx.HTTPError
        The failure of the last attempt.
    ObserwatorCancelledError
        If ``cancel`` returned True during the pause.
    """
    for number in count(1):
        try:
            return attempt()
        except httpx.HTTPError as exc:
            pause = again_after(exc, number)
            if pause is None:
                raise
        _client._pause(pause)
        if cancel is not None and cancel():
            raise ObserwatorCancelledError(message("common.cancelled"))
    raise AssertionError("unreachable")


def _stage(
    client: httpx.Client,
    archive: ArchiveFile,
    staging: Staging,
    *,
    source: str,
    zipped: bool,
) -> tuple[Path, int, str]:
    """
    GET one source file straight into the staging directory (DEV-19.7).

    The bytes are hashed while they stream to the staged file, which is checked
    there before it is moved into place (`_verify`: a file of a dataset too large
    for memory by its adapter, an archive that must be a ZIP as one); a refused
    file is removed at once.

    Returns
    -------
    tuple of (pathlib.Path, int, str)
        The staged file, its size and its SHA-256.

    Raises
    ------
    ObserwatorConnectionError
        If the request fails (``source_unavailable``).
    ObserwatorDataError
        If the adapter refuses the file (CAMELS-PL: ``release_layout``) or
        ``zipped`` bytes are no ZIP archive.
    ObserwatorValidationError
        If the adapter knows no such file (CAMELS-PL: no supported release).
    """

    def attempt() -> tuple[Path, int, str]:
        with client.stream("GET", archive.url) as response:
            response.raise_for_status()
            return staging.write(response.iter_bytes(_STREAM_CHUNK))

    try:
        staged, size, sha256 = _whole(attempt)
    except httpx.HTTPError as exc:
        raise _source_error(exc, archive.url, source=source) from exc
    try:
        _verify(archive, staged, zipped=zipped)
    except BaseException:
        staged.unlink(missing_ok=True)  # a refused file waits for no commit
        raise
    return staged, size, sha256


def _verify(archive: ArchiveFile, path: Path, *, zipped: bool) -> None:
    """
    Check a downloaded file before anything of it is written.

    A file of a dataset too large for memory (`_large`) is checked by its adapter
    first (`ProviderAdapter.verify_file`: CAMELS-PL's length, checksums and layout,
    ADR-036), so a refusal names what differs from the file asked; then ``zipped``
    bytes must form a ZIP archive, as those of every download.

    Raises
    ------
    ObserwatorDataError
        If the adapter refuses the file (CAMELS-PL: ``release_layout``) or
        ``zipped`` bytes are no ZIP archive.
    ObserwatorValidationError
        If the adapter knows no such file (CAMELS-PL: no supported release).
    """
    if _large(archive):
        _origin(archive)[0].adapter.verify_file(archive, path)
    if zipped:
        try:
            ZipFile(path).close()
        except BadZipFile as exc:
            raise ObserwatorDataError(
                message("fetch.invalid_zip_archive_from", url=archive.url)
            ) from exc


def _spool(
    client: httpx.Client,
    archive: ArchiveFile,
    target: Path,
    *,
    source: str,
    cancel: Cancel | None,
) -> DownloadResult:
    """
    GET one source file into the new file ``target`` as it streams, never into memory.

    The bytes go to ``target`` in pieces of `_STREAM_CHUNK`, flushed and fsynced;
    ``cancel`` is polled before each piece. They are not hashed here: the writer
    hashes the file it publishes (`obserwator.store.writer.write_archive`) and the
    adapter checks the checksums it pins (`ProviderAdapter.verify_file`).

    Returns
    -------
    DownloadResult
        ``file`` is ``target``, ``data`` empty; the headers of the answer.

    Raises
    ------
    ObserwatorConnectionError
        If the request fails (``source_unavailable``).
    ObserwatorDataError
        If ``Content-Length`` is invalid.
    ObserwatorCancelledError
        If ``cancel`` stops the download.
    """

    def attempt() -> tuple[httpx.Response, int | None]:
        with client.stream("GET", archive.url) as response:
            response.raise_for_status()
            length = _content_length(response)
            try:
                with target.open("xb") as stream:
                    for chunk in response.iter_bytes(_STREAM_CHUNK):
                        if cancel is not None and cancel():
                            raise ObserwatorCancelledError(message("common.cancelled"))
                        stream.write(chunk)
                    stream.flush()
                    os.fsync(stream.fileno())
            except httpx.HTTPError:
                target.unlink()  # the next attempt writes it from the start
                raise
        return response, length

    try:
        response, length = _whole(attempt, cancel=cancel)
    except httpx.HTTPError as exc:
        raise _source_error(exc, archive.url, source=source) from exc
    return DownloadResult(
        data=b"",
        url=str(response.url),
        etag=response.headers.get("ETag"),
        last_modified=response.headers.get("Last-Modified"),
        content_length=length,
        file=target,
    )


def _write_large(
    client: httpx.Client,
    root: PathArg | StoreHandle,
    archive: ArchiveFile,
    *,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> VersionResult:
    """
    Store a file of a dataset too large for memory as a version (`_large`, ADR-036).

    The file streams into a staging directory of the raw root's ``.incoming``
    (`_spool`), is checked there (`_verify`: by its adapter first) and only then
    published by `obserwator.store.writer.write_archive`, which links it into its
    version. The staging directory is removed whatever ends the call, so a refused,
    failed or cancelled download leaves no version and nothing in ``.incoming``.

    Returns
    -------
    VersionResult
        The version, as `obserwator.store.writer.write_archive` returns it.

    Raises
    ------
    ObserwatorConnectionError
        If the download fails (``source_unavailable``).
    ObserwatorDataError
        If the adapter refuses the file (CAMELS-PL: ``release_layout``), its name
        promises a ZIP it is not, or a header is invalid.
    ObserwatorCancelledError
        If ``cancel`` stops the download or the write.
    ObserwatorError
        If the raw root or the write is refused (`prepare_store`, `write_archive`).
    """
    # The writer imports this module, so it is imported lazily.
    from obserwator.store.writer import prepare_store, write_archive

    handle = prepare_store(root, kind="raw")
    incoming = handle.root / ".incoming"
    incoming.mkdir(exist_ok=True)
    scratch = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    scratch.mkdir()
    try:
        target = scratch / PurePosixPath(archive.server_path).name
        response = _spool(
            client, archive, target, source=_server(archive), cancel=cancel
        )
        _verify(archive, target, zipped=_zipped(archive))
        return write_archive(
            handle,
            archive=archive,
            response=response,
            on_notice=on_notice,
            cancel=cancel,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _download_loop(
    files: Sequence[ArchiveFile],
    save: Callable[[httpx.Client, ArchiveFile], FileResult],
    *,
    timeout: float,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
    filling: tuple[str | None, str | None, str | None] = (None, None, None),
) -> tuple[list[DownloadItem], list[FileResult]]:
    """
    Download every archive with ``save`` and report each file as an item.

    A failed file becomes a ``failed`` item and the others are still
    downloaded; a ČHMÚ candidate the server answers with HTTP 404 or 410, and a
    file the service does not publish now (PIG-PIB's readings of another month or
    none, ``details.reason`` ``other_file`` or ``nothing_published``), is a
    successful ``not_published`` item; ``cancel`` is polled before every file.
    ``filling`` is the period and the date of PIG-PIB's W and the release of
    CAMELS-PL's L in the ``license_terms`` notice (`_filling`); a provider whose
    dataset has several origins names them (`ProviderAdapter.dataset_origins`).
    """
    # store.types is imported lazily: the obserwator.store package imports this module.
    from obserwator.store.types import DownloadItem, Notice, Progress

    items: list[DownloadItem] = []
    written: list[FileResult] = []
    licensed: set[str] = set()
    with Client(
        answer_max_bytes=ARCHIVE_MAX_BYTES,
        answer_seconds=None,
        timeout=timeout,
        follow_redirects=True,
    ) as client:
        for index, archive in enumerate(files):
            if cancel is not None and cancel():
                items.extend(
                    DownloadItem(
                        _archive_slot(rest), rest.url, "cancelled", None, None, None
                    )
                    for rest in files[index:]
                )
                break
            provider, per_station = _origin(archive)
            slot = _archive_slot(archive)
            try:
                result = save(client, archive)
            except ObserwatorCancelledError:
                items.extend(
                    DownloadItem(
                        _archive_slot(rest), rest.url, "cancelled", None, None, None
                    )
                    for rest in files[index:]
                )
                break
            except ObserwatorError as exc:
                if per_station and exc.details.get("status") in _NOT_PUBLISHED:
                    item = DownloadItem(
                        slot, archive.url, "not_published", None, UNPUBLISHED, None
                    )
                elif exc.details.get("reason") in ("other_file", "nothing_published"):
                    item = DownloadItem(
                        slot, archive.url, "not_published", None, exc.detail, None
                    )
                else:
                    item = DownloadItem(
                        slot, archive.url, "failed", None, exc.detail, exc.code
                    )
            except OSError as exc:
                item = DownloadItem(
                    slot,
                    archive.url,
                    "failed",
                    None,
                    message(
                        "fetch.cannot_save_archive",
                        path=archive.server_path,
                        exc=reason(exc),
                    ),
                    "io_error",
                )
            else:
                written.append(result)
                item = DownloadItem(
                    slot, archive.url, "downloaded", result.path, None, None
                )
            items.append(item)
            if on_progress is not None:
                on_progress(
                    Progress(
                        index + 1,
                        len(files),
                        "archive",
                        item.status,
                        message(
                            "fetch.archive_downloaded", server_path=archive.server_path
                        )
                        if item.path is not None
                        else message(
                            "fetch.archive_not_downloaded",
                            server_path=archive.server_path,
                            error=item.error,
                        ),
                    )
                )
            if item.path is not None and provider.id not in licensed:
                licensed.add(provider.id)
                if on_notice is not None:
                    origins = provider.adapter.dataset_origins(archive.dataset)
                    lines = attribution(
                        *(origins or (provider_origin(provider.id),)),
                        processed=False,
                        period=filling[0],
                        date=filling[1],
                        release=filling[2],
                    )
                    on_notice(
                        Notice("info", "license_terms", provider.license_notice(lines))
                    )
    return items, written


def _download_plain(
    files: Sequence[ArchiveFile],
    directory: Path,
    *,
    force: bool,
    timeout: float,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[DownloadItem], list[FileResult]]:
    """
    Write the archives as ordinary files below ``directory`` (DEV-19.5 to DEV-19.9).

    The names are the server paths. The output directory is checked first
    (`refuse_directory`), then the full target list with the directory's
    ``ATTRIBUTION.txt``, both before the first request (`plan_plain`,
    `plan_attribution`, `refuse`); each file is streamed to the staging
    directory, verified and moved into place with ``os.replace`` (the file a
    service publishes now, PIG-PIB's tables, is its adapter's run of queries,
    `_run_response`). A file of a dataset too large for memory (CAMELS-PL's
    release) is checked by its adapter before it is moved
    (`ProviderAdapter.verify_file`, `_stage`): a refused one is a failed item and
    nothing of it is written. Once a file is written, the attribution file gets
    the lines of the verbatim files (ADR-012; PIG-PIB's W with the years of the
    files and the day) and is the last entry of the returned files.

    Raises
    ------
    ObserwatorError
        ``conflict`` (``output_in_store`` with the directory as the path for a
        directory that is or lies in a store; ``duplicate_output_name``,
        ``output_in_store`` for a target that would enter a store below the
        directory, ``output_exists``) before anything is requested or written.
    OSError
        If the output directory cannot be created.
    """
    refuse_directory(directory)
    period, day, release = _filling(files, datetime.now(UTC).date())
    lines = attribution(
        *dict.fromkeys(
            origin for archive in files for origin in dataset_origins(archive.dataset)
        ),
        processed=False,
        period=period,
        date=day,
        release=release,
    )
    attribution_entry = plan_attribution(directory, lines)
    refuse(
        [
            *plan_plain(
                directory, [archive.server_path for archive in files], force=force
            ),
            *([] if attribution_entry is None else [attribution_entry]),
        ]
    )
    runs: dict[str, DownloadResult | ObserwatorError] = {}
    with Staging(directory) as staging:

        def save(client: httpx.Client, archive: ArchiveFile) -> FileResult:
            if _by_runs(archive):
                response = _run_response(client, archive, cancel=cancel, runs=runs)
                staged, size, sha256 = staging.write((response.data,))
            else:
                staged, size, sha256 = _stage(
                    client,
                    archive,
                    staging,
                    source=_server(archive),
                    zipped=_zipped(archive),
                )
            target = directory.joinpath(*archive.server_path.split("/"))
            return staging.commit(staged, target, size, sha256)

        items, written = _download_loop(
            files,
            save,
            timeout=timeout,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
            filling=(period, day, release),
        )
    if written and (noted := write_attribution(directory, lines)) is not None:
        written = [*written, noted]
    return items, written


def _download_store(
    files: Sequence[ArchiveFile],
    root: Path,
    *,
    timeout: float,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[DownloadItem], list[FileResult]]:
    """
    Publish the archives as versions in the store at ``root`` (``write_archive``).

    Every file is fetched (there is no freshness check; the file a service
    publishes now, PIG-PIB's tables, by its adapter's run, `_run_response`) and
    gets the status of its version: ``new``, ``unchanged`` or ``relabeled``. A file
    of a dataset too large for memory (CAMELS-PL's release) streams into the root's
    ``.incoming`` and is checked by its adapter before it is written
    (`_write_large`); a refused one is a failed item and leaves nothing.

    Raises
    ------
    ObserwatorStoreError
        If ``root`` is no usable store (the layout has no marker).
    ObserwatorStoreConflictError
        If the root nests a store or holds foreign files.
    """
    # The writer imports this module, so it is imported lazily.
    from obserwator.store.types import Notice
    from obserwator.store.writer import prepare_store, write_archive

    handle = prepare_store(root)
    runs: dict[str, DownloadResult | ObserwatorError] = {}

    def forward(notice: Notice) -> None:
        # The license notice is sent once per provider by the loop.
        if on_notice is not None and notice.code != "license_terms":
            on_notice(notice)

    def save(client: httpx.Client, archive: ArchiveFile) -> FileResult:
        if _large(archive):
            version = _write_large(
                client, handle, archive, on_notice=forward, cancel=cancel
            )
        else:
            response = (
                _run_response(client, archive, cancel=cancel, runs=runs)
                if _by_runs(archive)
                else _archive_response(
                    client,
                    archive.url,
                    source=_server(archive),
                    zipped=_zipped(archive),
                )
            )
            version = write_archive(
                handle,
                archive=archive,
                response=response,
                on_notice=forward,
                cancel=cancel,
            )
        return FileResult(
            version.path, version.path.stat().st_size, version.sha256, version.status
        )

    return _download_loop(
        files,
        save,
        timeout=timeout,
        on_progress=on_progress,
        on_notice=on_notice,
        cancel=cancel,
        filling=_filling(files, datetime.now(UTC).date()),
    )


def download_archives(
    dataset: str,
    /,
    *,
    years: YearsArg | None = None,
    months: MonthsArg | None = None,
    params: Iterable[Literal["H", "Q", "T"]] | None = None,
    stations: Iterable[str] | None = None,
    release: str | None = None,
    output_dir: PathArg | None = None,
    root: PathArg | None = None,
    force: bool = False,
    timeout: float = DOWNLOAD_TIMEOUT,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> DownloadReport:
    """
    Download the source files of a dataset as plain files or into the raw root.

    With ``output_dir`` (plain mode, DEV-19.1) every file of `archive_files`
    is written as ``<output_dir>/<server_path>``: before the first request the
    full list of targets is checked and an existing target without ``force``,
    a duplicate name or a directory that is, or lies in, a store is a
    ``conflict`` that lists every path; each file is streamed to
    ``<output_dir>/.obserwator-incoming/<host>_<pid>_<token>/``, hashed while it
    streams, verified and moved into place with ``os.replace``, so an
    interrupted download leaves no partial file. Without ``output_dir`` the
    files are published as versions in the raw root at ``root`` (ADR-017; the
    default raw root when ``root`` is not given: ``OBSERWATOR_RAW_ROOT``,
    ``[obserwator] raw_root`` of ``nogat.toml`` or ``<data_dir>/obserwator-raw``);
    only the datasets of the store are accepted. A failed file becomes a
    ``failed`` item and the remaining files are still downloaded. Per-station
    files (ČHMÚ, the per-station synop archives of IMGW-PIB) are candidates
    that are fetched without a listing: a candidate the
    server answers with HTTP 404 or 410 is a successful ``not_published``
    item. The files of ``pl.imgw.actinometric`` are found in the server's
    folder index before the first file is fetched (ADR-023): every station,
    the year folders of the selected years and the files outside the year
    folders. Only names ending with ``.zip`` must be ZIP archives. PIG-PIB's tables
    (``pl.pig.groundwater_readings``, ``…_chemistry``, ``…_watchlist``, ADR-035)
    are the pages of one run of ArcGIS queries in Obserwator's container of
    answers, as their service publishes them now: a month of readings the service
    no longer holds (another month published) is a successful ``not_published``
    item, and ``ATTRIBUTION.txt`` carries PIG-PIB's W with the years of the files
    and the day. CAMELS-PL's release (``pl.camels.release``, ADR-036) is the ZIP of
    the newest supported release, or of ``release``: too large for memory, it
    streams into a file (in store mode one of the raw root's ``.incoming``), and
    its adapter checks its length, checksums and layout there before anything of
    it is written (`ProviderAdapter.verify_file`); a refused file is a ``failed``
    item (``data_error``, the text naming what differs) and leaves nothing.

    Parameters
    ----------
    dataset : str
        Key, slug or legacy alias of an archive dataset.
    years : YearsArg or None, optional
        Archive years: a number, a range ``"a-b"``, a list ``"a,b"`` or an
        iterable of these. Required except for ``cz.chmu.meteo_daily``, which
        rejects it, and PIG-PIB's chemistry and watch list (one file each, no
        years).
    months : MonthsArg or None, optional
        Months 1-12 of physically monthly files; None selects all months.
        Rejected for ČHMÚ datasets; for the per-station synop archives of
        IMGW-PIB the monthly files of the whole country (see `archive_files`).
    params : iterable of {"H", "Q", "T"} or None, optional
        Parameters of ``pl.imgw.hydro_semiannual``; None selects all three.
    stations : iterable of str or None, optional
        Station codes: ČHMÚ WIGOS identifiers, required for ČHMÚ datasets;
        9-digit IMGW-PIB codes for the per-station synop archives; rejected for
        other IMGW-PIB datasets.
    release : str or None, optional
        A release of a dataset published as releases (CAMELS-PL's
        ``pl.camels.release``): its file instead of the newest supported
        release's; refused for any other dataset (``details["reason"]``
        ``"not_released"``) and for a release Obserwator refuses or does not
        know (``"refused"``, ``"unknown_release"``).
    output_dir : str or os.PathLike or None, optional
        Plain mode: directory of the files, created when missing. Excludes
        ``root``.
    root : str or os.PathLike or None, optional
        Store mode: the raw root; None (with no ``output_dir``) is the
        default raw root.
    force : bool, optional
        Plain mode: replace existing target files (each atomically, nothing
        else is deleted). Store mode: the files are fetched again anyway and
        a version is never overwritten, so it changes nothing.
    timeout : float, optional
        Request timeout in seconds, per file.
    on_progress : ProgressHook or None, optional
        Called after every file with status ``downloaded``,
        ``not_published`` or ``failed``.
    on_notice : NoticeHook or None, optional
        Receives the ``license_terms`` notice of the provider once, after the
        first downloaded file.
    cancel : Cancel or None, optional
        Polled before every file; returning ``True`` stops the download and
        reports the remaining files as ``cancelled``.

    Returns
    -------
    DownloadReport
        The mode, the absolute ``output_dir`` or ``root``, one item per file
        in download order (the slot, URL, status, written path and, for
        a failed file, the error text and code: ``source_unavailable``,
        ``data_error`` or ``io_error``; a ``not_published`` item has no path,
        the error ``"not published"`` and no code) and ``files``: the files
        written with their size, SHA-256 and status (``written`` or
        ``replaced`` in plain mode, ``new``, ``unchanged`` or ``relabeled``
        in store mode).

    Raises
    ------
    ObserwatorValidationError
        If the dataset, years, months, params, stations or release are invalid
        (``details["option"]``); if both ``output_dir`` and ``root`` are
        given (``details["reason"]="exclusive_options"``); or if a store
        download names a dataset outside the store
        (``details["reason"]="not_in_store"``).
    ObserwatorError
        ``conflict`` in plain mode before any request: an output directory that
        is or lies in a store (``output_in_store``, ``details["paths"]`` is the
        directory), then an existing target without ``force``
        (``output_exists``), duplicate names (``duplicate_output_name``) or a
        target that would enter a store below the directory
        (``output_in_store``); ``details["paths"]`` lists every such path. In
        store mode ``store_unavailable`` (a layout without a marker, or a data
        root: ``details["reason"]="wrong_root"``) or ``conflict`` (a nested
        store, ``nested_store``, or a root with other files, ``not_empty``).
    OSError
        If the output directory cannot be created.

    Examples
    --------
    >>> report = download_archives(
    ...     "meteo/miesieczne/synop", years=1998, output_dir="data/synop"
    ... )
    >>> [item.status for item in report.items]
    ['downloaded']
    >>> [file.status for file in report.files]
    ['written']
    """
    # The selection is checked offline first; the folder index is read only for
    # a download that can take place.
    files = _download_files(
        dataset,
        years=years,
        months=months,
        params=params,
        stations=stations,
        release=release,
        index=False,
    )
    descriptor = get_dataset(dataset)
    target = resolve_target(output_dir=output_dir, root=root)
    # store.types is imported lazily: the obserwator.store package imports this module.
    from obserwator.store.types import DownloadReport

    if target.mode != "plain" and not descriptor.in_store:
        raise ObserwatorValidationError(
            message("fetch.not_in_store", dataset=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "not_in_store",
            },
        )
    if get_provider(descriptor.provider).adapter.indexed(descriptor):
        files = _download_files(
            dataset, years=years, months=months, params=params, stations=stations
        )
    if target.mode == "plain":
        items, written = _download_plain(
            files,
            target.path,
            force=force,
            timeout=timeout,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
        directory, store = target.path, None
    else:
        items, written = _download_store(
            files,
            target.path,
            timeout=timeout,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
        directory, store = None, target.path
    cancelled = any(item.status == "cancelled" for item in items)
    return DownloadReport(
        target.mode, directory, store, tuple(items), tuple(written), cancelled
    )


# ============================================================================
# Paced requests of a harvest (ADR-030 D9)
# ============================================================================

MIN_SPACING = 5.0
"""
The default floor of a paced run: the shortest spacing of two requests, in seconds
(ADR-030 D9).

A provider declares its own floor (`obserwator.providers.base.ProviderAdapter`'s
``min_spacing``, ADR-048 D7), this by default; a run without a deadline, or whose
deadline has passed (a missed night caught up later), asks at its floor, and a run
with a deadline never asks closer.
"""
LOWEST_FLOOR = 1.0
"""
The lowest floor a paced run accepts, in seconds (ADR-048 D7).

A paced run is one request at a time, never a burst: a floor below one second is a
declaration's mistake (milliseconds for seconds), not a provider's pace. It keeps a
run at half of the strictest published limit of a source Obserwator asks (FMI's 600
requests per 5 minutes).
"""
BACKOFF: tuple[float, ...] = (60.0, 120.0, 240.0)
"""
Seconds waited after an answer 429 or 5xx before the request is asked again.

A request still refused after the last wait skips its station until the next run.
"""
CONNECTION_FAILURES = 3
"""Requests in a row without any answer (timeouts, network errors) that end a paced run."""
_GZIP: Mapping[str, str] = MappingProxyType({"Accept-Encoding": "gzip"})
_PACE_UNTIL = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])$")
_TICK = 1.0
"""The longest single sleep of a paced run: a cancel is noticed within it."""
_UNAVAILABLE: ErrorCode = "source_unavailable"


class Clock(Protocol):
    """The time of a paced run: a test gives a fake one, so that no test sleeps."""

    def now(self) -> datetime:
        """The current time, UTC."""
        ...

    def sleep(self, seconds: float, /) -> None:
        """Wait ``seconds``."""
        ...


class SystemClock:
    """The real clock of a paced run: `datetime.now` in UTC and `time.sleep`."""

    def now(self) -> datetime:
        """The current time, UTC."""
        return datetime.now(UTC)

    def sleep(self, seconds: float, /) -> None:
        """Wait ``seconds``."""
        time.sleep(seconds)


def _clock() -> Clock:
    """The clock of a paced run (tests replace it)."""
    return SystemClock()


class _Pacer:
    """
    One request to a provider at a time, each at least the floor after the one before.

    An adapter whose check and sync ask its files one by one keeps one of its own (SMHI,
    Syke; ADR-048 D7); the clock is `_clock`, so a test runs without sleeping.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last: datetime | None = None

    def wait(self, floor: float, cancel: Callable[[], bool] | None = None) -> None:
        """
        Wait until ``floor`` seconds have passed since the last request.

        Never longer than ``floor``: a last request the clock places in its future (a
        clock set back) counts as one just made.

        Raises
        ------
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting.
        """
        with self._lock:
            clock = _clock()
            if self._last is not None:
                now = clock.now()
                until = min(self._last, now) + timedelta(seconds=floor)
                while (left := (until - clock.now()).total_seconds()) > 0:
                    if cancel is not None and cancel():
                        raise ObserwatorCancelledError(message("common.cancelled"))
                    clock.sleep(min(left, 1.0))
            self._last = clock.now()


def pace_deadline(
    until: str | None, /, *, now: datetime, tz: tzinfo | None = None
) -> datetime | None:
    """
    The deadline of ``--pace-until HH:MM``: that time of the local day of ``now``.

    A deadline that has already passed is kept as it is: the run asks at its floor
    (`PacedSession.min_spacing`), as a missed night caught up later does.

    Parameters
    ----------
    until : str or None
        ``HH:MM`` (24 h), local time; None for no deadline.
    now : datetime.datetime
        The current time (aware).
    tz : datetime.tzinfo or None, optional
        The local time zone; None is the system's.

    Returns
    -------
    datetime.datetime or None
        The deadline in UTC; None without ``until``.

    Raises
    ------
    ObserwatorValidationError
        If ``until`` is no ``HH:MM`` (``details.option`` ``pace_until``).
    """
    if until is None:
        return None
    match = _PACE_UNTIL.fullmatch(until) if isinstance(until, str) else None
    if match is None:
        raise ObserwatorValidationError(
            message("fetch.pace_until_invalid", value=until),
            details={"option": "pace_until", "value": str(until)},
        )
    local = now.astimezone(tz).replace(
        hour=int(match[1]), minute=int(match[2]), second=0, microsecond=0
    )
    return local.astimezone(UTC)


def duration_text(seconds: float) -> str:
    """A length of time to plan by: whole minutes up to an hour and a half, then hours."""
    minutes = math.ceil(seconds / 60)
    return f"{minutes} min" if minutes <= 90 else f"{seconds / 3600:.1f} h"


@dataclass(frozen=True)
class PacedRequest:
    """
    One planned request of a paced run (`PacedSession.run`).

    Attributes
    ----------
    url : str
        The address to ask.
    station : str
        The station it belongs to: a request refused after the backoff skips the
        station's other requests of the run.
    headers : Mapping of str to str, optional
        Request headers (the user agent a source needs).
    data : Mapping of str to str or None, optional
        A form: the request is a POST of it (an ArcGIS query, whose long address
        answers 404, ADR-035); None for a GET.
    follow : callable or None, optional
        Called with the answer of an answered request: the next request it asks for
        (the next page of a harvest by ``OBJECTID`` watermark, ADR-035), asked right
        after it, or None (ČHMÚ's day files, whose answer it only reads: their last
        time, ADR-030 erratum of 2026-12-09); None for a request
        without one.
    at_floor : bool, optional
        Asked a floor's spacing after the one before (`PacedSession.min_spacing`),
        whatever time is left to the deadline: the pages of a table, whose number the
        spread cannot know.
    """

    url: str
    station: str
    headers: Mapping[str, str] = MappingProxyType({})
    data: Mapping[str, str] | None = None
    follow: Callable[[httpx.Response], PacedRequest | None] | None = field(
        default=None, compare=False
    )
    at_floor: bool = False


@dataclass(frozen=True)
class PacedOutcome:
    """
    What came of one planned request of a paced run.

    Attributes
    ----------
    request : PacedRequest
        The request.
    status : {"answered", "failed", "skipped", "stopped", "cancelled"}
        ``answered``: an answer 2xx, or 404 or 410 (nothing published for the
        station), kept in the spool; ``failed``: no answer (a connection failure),
        another refusal (kept in the spool) or an answer the spool could not keep;
        ``skipped``: the station was refused (429 or 5xx) after the backoff, by this
        request or an earlier one of the station; ``stopped``: not asked, the run
        ended after `CONNECTION_FAILURES` connection failures in a row;
        ``cancelled``: not asked, the run was cancelled.
    http_status : int or None, optional
        The status of the last answer; None without one.
    attempts : int, optional
        Requests made for it, the retries of the backoff included.
    asked_at : datetime.datetime or None, optional
        When it was last asked (UTC); None when it was not.
    error : str or None, optional
        Why it failed, was skipped or not asked; None when answered.
    error_code : ErrorCode or None, optional
        The code of that error: ``source_unavailable`` (no answer, a refusal, a
        skipped station, a stopped run), ``io_error`` (the spool did not keep the
        answer) or ``cancelled``; None when answered.
    """

    request: PacedRequest
    status: Literal["answered", "failed", "skipped", "stopped", "cancelled"]
    http_status: int | None = None
    attempts: int = 0
    asked_at: datetime | None = None
    error: str | None = None
    error_code: ErrorCode | None = None


class _Refused(Exception):
    """A request still answered 429 or 5xx after the backoff."""

    def __init__(self, response: httpx.Response) -> None:
        super().__init__(response.status_code)
        self.response = response


class _Stopped(Exception):
    """`CONNECTION_FAILURES` requests in a row without any answer."""

    def __init__(self, failure: httpx.RequestError) -> None:
        super().__init__(str(failure))
        self.failure = failure


def _backs_off(status: int) -> bool:
    """Whether an answer is retried after a wait: 429 Too Many Requests and 5xx."""
    return status == 429 or status >= 500


class PacedSession:
    """
    The requests of one run, one at a time, spread evenly to a deadline (ADR-030 D9).

    The one place of the pacing, the backoff and gzip of Obserwator's harvests:

    - **Pacing:** each request waits until a spacing has passed since the one
      before: with a deadline the time left divided by the requests left plus one
      (`run` spreads its requests so that the last one comes a spacing before the
      deadline), never less than the session's floor (``min_spacing``, the floor
      its provider declares); without a deadline, or with one already passed, the
      floor.
    - **Backoff:** an answer 429 or 5xx is asked again after each wait of
      `BACKOFF` (60, 120 and 240 s); still refused, the request is refused.
    - **Connection failures:** `CONNECTION_FAILURES` requests in a row without any
      answer end the run; any answer resets the count.
    - **gzip:** every request asks for a gzip-compressed answer, which httpx
      decompresses.
    - **Captures:** every answer (each attempt's, refusals included) goes to the
      capture spool when its address belongs to a capture dataset (ADR-030 D3).

    Parameters
    ----------
    deadline : datetime.datetime or None, optional
        When the requests should be done (`pace_deadline`); None for none.
    clock : Clock or None, optional
        The clock (tests give a fake one); None is the system's.
    timeout : float, optional
        Timeout of each request in seconds.
    cancel : Cancel or None, optional
        Polled before each request and during every wait.
    source : str, optional
        The server's name in the texts of a failed request.
    min_spacing : float, optional
        The floor: the shortest spacing of two requests, in seconds; the floor
        declared by the provider whose data the run asks
        (`obserwator.providers.base.ProviderAdapter.min_spacing`, ADR-048 D7),
        `MIN_SPACING` (5 s) by default.

    Raises
    ------
    ValueError
        If ``min_spacing`` is no finite number of seconds of at least
        `LOWEST_FLOOR` (1 s).
    """

    def __init__(
        self,
        *,
        deadline: datetime | None = None,
        clock: Clock | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        cancel: Cancel | None = None,
        source: str = "IMGW",
        min_spacing: float = MIN_SPACING,
    ) -> None:
        if (
            isinstance(min_spacing, bool)
            or not isinstance(min_spacing, int | float)
            or not math.isfinite(min_spacing)
            or min_spacing < LOWEST_FLOOR
        ):
            raise ValueError(
                "A paced run's floor must be a finite number of seconds of at least "
                f"{LOWEST_FLOOR:g}, not {min_spacing!r}"
            )
        self.deadline = deadline
        self.clock = _clock() if clock is None else clock
        self.source = source
        self.min_spacing = float(min_spacing)
        """The floor of the run: the shortest spacing of two requests, in seconds."""
        self._timeout = timeout
        self._cancel = cancel
        self._client: httpx.Client | None = None
        self._last: datetime | None = None
        self._failures = 0
        self.requests = 0
        """Requests made: the retries of the backoff included."""
        self.answers = 0
        """Answers received, whatever their status."""
        self.stopped = False
        """Whether `run` ended after `CONNECTION_FAILURES` connection failures in a row."""

    def __enter__(self) -> PacedSession:
        """Open the client of the run (gzip-compressed answers)."""
        self._client = Client(
            timeout=self._timeout,
            headers=dict(_GZIP),
            answer_max_bytes=ARCHIVE_MAX_BYTES,
            answer_seconds=None,
            retries=False,  # `BACKOFF` and the deadline are its own
        )
        return self

    def __exit__(self, *exc: object) -> None:
        """Close the client of the run."""
        if self._client is not None:
            self._client.close()
            self._client = None

    def _check_cancel(self) -> None:
        if self._cancel is not None and self._cancel():
            raise ObserwatorCancelledError(message("common.cancelled"))

    def _wait_until(self, moment: datetime) -> None:
        """Sleep until ``moment`` in steps of at most `_TICK`, polling ``cancel``."""
        while True:
            self._check_cancel()
            left = (moment - self.clock.now()).total_seconds()
            if left <= 0:
                return
            self.clock.sleep(min(left, _TICK))

    def spacing(self, left: int | None) -> float:
        """
        The spacing of the next request after the one before, in seconds.

        Parameters
        ----------
        left : int or None
            The requests left to the deadline, the next one included; None for a
            request outside the spread (a station list): `min_spacing`.

        Returns
        -------
        float
            The time left to the deadline divided by ``left + 1``, at least
            `min_spacing`; `min_spacing` without a deadline or a request before.
        """
        if left is None or self.deadline is None or self._last is None:
            return self.min_spacing
        remaining = (self.deadline - self._last).total_seconds()
        return max(self.min_spacing, remaining / (left + 1))

    def _ask(
        self,
        url: str,
        headers: Mapping[str, str],
        data: Mapping[str, str] | None = None,
    ) -> tuple[httpx.Response, bool]:
        """
        One attempt: the GET (or the POST of a form), counted, its answer to the spool.

        Returns the answer and whether the spool kept it (always True for an
        address of no capture dataset). A request without an answer raises the
        `httpx.RequestError`, or `_Stopped` when it is the last one of
        `CONNECTION_FAILURES` in a row.
        """
        # The captures import this module, so they are reached at call time.
        from obserwator.captures import capture_dataset, keep_response

        assert self._client is not None, "PacedSession is used outside its with"
        self._check_cancel()
        self._last = self.clock.now()
        self.requests += 1
        try:
            response = (
                self._client.get(url, headers=dict(headers))
                if data is None
                else self._client.post(url, data=dict(data), headers=dict(headers))
            )
        except httpx.RequestError as exc:
            self._failures += 1
            if self._failures >= CONNECTION_FAILURES:
                raise _Stopped(exc) from exc
            raise
        self._failures = 0
        self.answers += 1
        kept = (
            capture_dataset(str(response.url)) is None
            or keep_response(response) is not None
        )
        return response, kept

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        left: int | None = None,
        data: Mapping[str, str] | None = None,
    ) -> tuple[httpx.Response, bool, int]:
        """
        One request of the run: paced, asked again after 429 or 5xx.

        Parameters
        ----------
        url : str
            The address.
        headers : Mapping of str to str or None, optional
            Request headers besides gzip's.
        left : int or None, optional
            The requests left to the deadline, this one included (`spacing`).
        data : Mapping of str to str or None, optional
            A form to POST (an ArcGIS query); None for a GET.

        Returns
        -------
        tuple of (httpx.Response, bool, int)
            The last answer, whether the spool kept every answer of a capture
            source, and the attempts made.

        Raises
        ------
        httpx.RequestError
            If no answer came (a connection failure).
        ObserwatorCancelledError
            If ``cancel`` returned True.
        """
        if self._last is not None:
            self._wait_until(self._last + timedelta(seconds=self.spacing(left)))
        sent = dict(headers or {})
        response, kept = self._ask(url, sent, data)
        attempts = 1
        for pause in BACKOFF:
            if not _backs_off(response.status_code):
                break
            self._wait_until(self.clock.now() + timedelta(seconds=pause))
            response, again = self._ask(url, sent, data)
            kept, attempts = kept and again, attempts + 1
        return response, kept, attempts

    def fetch(
        self, url: str, *, headers: Mapping[str, str] | None = None
    ) -> httpx.Response:
        """
        One request that the run cannot do without (a station list): a success or an error.

        Paced at `min_spacing` and asked again after 429 or 5xx as `get`.

        Parameters
        ----------
        url : str
            The address.
        headers : Mapping of str to str or None, optional
            Request headers besides gzip's.

        Returns
        -------
        httpx.Response
            An answer 2xx.

        Raises
        ------
        ObserwatorConnectionError
            If no answer came or the last answer was no success
            (``source_unavailable``).
        ObserwatorCancelledError
            If ``cancel`` returned True.
        """
        try:
            response, _, _ = self.get(url, headers=headers)
            response.raise_for_status()
        except _Stopped as exc:
            raise _source_error(exc.failure, url, source=self.source) from exc
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.source) from exc
        return response

    def run(
        self,
        requests: Sequence[PacedRequest],
        *,
        on_progress: ProgressHook | None = None,
    ) -> list[PacedOutcome]:
        """
        Ask every request in order, spread to the deadline (see the class).

        A station refused after the backoff is skipped: its later requests are not
        asked and the spread is computed without them. After `CONNECTION_FAILURES`
        connection failures in a row the rest is ``stopped``; after a cancel,
        ``cancelled``. A request with a ``follow`` that was answered with a success
        is followed right away by the request it gives (the pages of a harvest by
        watermark), which joins the spread from then on.

        Parameters
        ----------
        requests : sequence of PacedRequest
            The requests, those of one station together.
        on_progress : ProgressHook or None, optional
            Called after each request (unit ``request``) with its status and a line
            naming its time, HTTP status and address.

        Returns
        -------
        list of PacedOutcome
            One per request asked or planned, followed ones included, in order.
        """
        # store.types is imported lazily: the obserwator.store package imports this module.
        from obserwator.store.types import Progress

        pending = deque(requests)
        outcomes: list[PacedOutcome] = []
        skipped: dict[str, PacedOutcome] = {}
        left = len(requests)
        ended: Literal["stopped", "cancelled"] | None = None
        while pending:
            request = pending.popleft()
            if ended is not None:
                outcome = PacedOutcome(
                    request,
                    ended,
                    error=self._ended_text(ended),
                    error_code="cancelled" if ended == "cancelled" else _UNAVAILABLE,
                )
            elif request.station in skipped:
                before = skipped[request.station]
                outcome = PacedOutcome(
                    request,
                    "skipped",
                    before.http_status,
                    error=before.error,
                    error_code=_UNAVAILABLE,
                )
            else:
                outcome, response = self._one(request, left)
                left -= 1
                if outcome.status == "skipped":
                    skipped[request.station] = outcome
                    left -= sum(
                        1 for later in pending if later.station == request.station
                    )
                elif outcome.status == "cancelled":
                    ended = "cancelled"
                elif outcome.status == "stopped":
                    ended, self.stopped = "stopped", True
                    # The third failure itself is a failed request.
                    outcome = replace(outcome, status="failed")
                elif (
                    outcome.status == "answered"
                    and request.follow is not None
                    and response is not None
                    and response.is_success
                ):
                    following = request.follow(response)
                    if following is not None:
                        pending.appendleft(following)
                        left += 1
            outcomes.append(outcome)
            if on_progress is not None:
                on_progress(
                    Progress(
                        len(outcomes),
                        len(outcomes) + len(pending),
                        "request",
                        outcome.status,
                        message(
                            "fetch.paced_request",
                            time=_stamp(outcome.asked_at),
                            status=outcome.http_status or "—",
                            url=request.url,
                        ),
                    )
                )
        return outcomes

    def _ended_text(self, ended: Literal["stopped", "cancelled"]) -> str:
        if ended == "cancelled":
            return message("common.cancelled")
        return message("fetch.paced_run_stopped", failures=CONNECTION_FAILURES)

    def _one(
        self, request: PacedRequest, left: int
    ) -> tuple[PacedOutcome, httpx.Response | None]:
        """Ask one planned request (see `run`): its outcome and its last answer."""
        try:
            response, kept, attempts = self.get(
                request.url,
                headers=request.headers,
                left=None if request.at_floor else left,
                data=request.data,
            )
        except ObserwatorCancelledError:
            return PacedOutcome(
                request,
                "cancelled",
                error=message("common.cancelled"),
                error_code="cancelled",
            ), None
        except _Stopped as exc:
            error = _source_error(exc.failure, request.url, source=self.source)
            return PacedOutcome(
                request,
                "stopped",
                attempts=1,
                asked_at=self._last,
                error=error.detail,
                error_code=_UNAVAILABLE,
            ), None
        except httpx.RequestError as exc:
            error = _source_error(exc, request.url, source=self.source)
            return PacedOutcome(
                request,
                "failed",
                attempts=1,
                asked_at=self._last,
                error=error.detail,
                error_code=_UNAVAILABLE,
            ), None
        status = response.status_code
        if _backs_off(status):
            text = message(
                "fetch.paced_station_skipped",
                station=request.station,
                status=status,
                url=request.url,
                attempts=attempts,
            )
            return PacedOutcome(
                request, "skipped", status, attempts, self._last, text, _UNAVAILABLE
            ), response
        if not kept:
            text = message("fetch.paced_not_kept", url=request.url)
            return PacedOutcome(
                request, "failed", status, attempts, self._last, text, "io_error"
            ), response
        if response.is_success or status in _NOT_PUBLISHED:
            return PacedOutcome(
                request, "answered", status, attempts, self._last
            ), response
        text = message(
            "fetch.server_returned_http",
            source=self.source,
            status=status,
            url=request.url,
        )
        return PacedOutcome(
            request, "failed", status, attempts, self._last, text, _UNAVAILABLE
        ), response


def _stamp(moment: datetime | None) -> str:
    """An instant of a paced run in its progress lines: UTC to the second, ``Z``."""
    if moment is None:
        return "—"
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ============================================================================
# ArcGIS REST queries of PIG-PIB (ADR-035)
# ============================================================================

ARCGIS_PAGE = 1000
"""Rows of one page of an ArcGIS query: the services' ``maxRecordCount`` (ADR-035)."""
ARCGIS_SPACING = 2.0
"""The shortest spacing of two requests to PIG-PIB's services, in seconds (W11)."""


@dataclass(frozen=True)
class ArcgisAnswer:
    """
    One answer of an ArcGIS query, as it came (ADR-035).

    Attributes
    ----------
    address : str
        The query's URL with its form as the query string (`arcgis_address`): what a
        capture keeps of it.
    received_at : datetime.datetime
        When it came (UTC).
    status : int
        Its HTTP status.
    content : bytes
        Its body as it came.
    """

    address: str
    received_at: datetime
    status: int
    content: bytes


def arcgis_address(url: str, form: Mapping[str, str], /) -> str:
    """
    The address of an ArcGIS query: its URL with its form as the query string.

    Parameters
    ----------
    url : str
        The ``…/MapServer/<layer>/query`` URL.
    form : Mapping of str to str
        The parameters POSTed, in their order.

    Returns
    -------
    str
        ``<url>?<form>``, URL-encoded.
    """
    return f"{url}?{urlencode(list(form.items()))}"


class _Spacing:
    """
    One request of a server at a time, at least a spacing apart (PIG-PIB, W11).

    Shared by every request of a process, so the downloads of one sync are paced as
    one run; time is the run's clock (`_clock`), as `PacedSession` keeps it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last: datetime | None = None

    def wait(self, seconds: float) -> None:
        """Sleep until ``seconds`` after the previous request, then claim it."""
        with self._lock:
            clock = _clock()
            if self._last is not None:
                elapsed = max((clock.now() - self._last).total_seconds(), 0.0)
                if elapsed < seconds:
                    clock.sleep(seconds - elapsed)
            self._last = clock.now()


_ARCGIS = _Spacing()


def arcgis_query(
    client: httpx.Client,
    url: str,
    form: Mapping[str, str],
    /,
    *,
    source: str,
    cancel: Cancel | None = None,
) -> tuple[ArcgisAnswer, dict[str, Any]]:
    """
    One ArcGIS query: a POST of its form, paced, asked again after 429 or 5xx.

    A long address answers 404 at PIG-PIB's services, so every query is a POST.
    Requests to the services are at least `ARCGIS_SPACING` seconds apart in a
    process; an answer 429 or 5xx is asked again after each wait of `BACKOFF`.

    Parameters
    ----------
    client : httpx.Client
        The client of the run.
    url : str
        The ``…/MapServer/<layer>/query`` URL.
    form : Mapping of str to str
        The query's parameters, in their order.
    source : str
        The server's name in the texts of a failure.
    cancel : callable or None, optional
        Polled before each request.

    Returns
    -------
    tuple of (ArcgisAnswer, dict)
        The answer as it came and its JSON object.

    Raises
    ------
    ObserwatorConnectionError
        ``source_unavailable``: no answer, an HTTP error still after the backoff, an
        answer that is no JSON (an access block's HTML page; ``details.reason``
        ``not_json``) or an ArcGIS error ``{"error": …}`` answered with HTTP 200
        (``provider_error``, with ``provider_code`` and ``provider_text``).
    ObserwatorCancelledError
        If ``cancel`` returned True.
    """
    address = arcgis_address(url, form)
    clock = _clock()
    for pause in (*BACKOFF, None):
        if cancel is not None and cancel():
            raise ObserwatorCancelledError(message("common.cancelled"))
        _ARCGIS.wait(ARCGIS_SPACING)
        try:
            response = client.post(url, data=dict(form))
        except httpx.HTTPError as exc:
            raise _source_error(exc, address, source=source) from exc
        if pause is None or not _backs_off(response.status_code):
            break
        clock.sleep(pause)
    answer = ArcgisAnswer(
        address, clock.now().astimezone(UTC), response.status_code, response.content
    )
    if not response.is_success:
        status = response.status_code
        raise ObserwatorConnectionError(
            message(
                "fetch.server_returned_http", source=source, status=status, url=address
            ),
            details={"url": address, "reason": "http_status", "status": status},
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise ObserwatorConnectionError(
            message("fetch.arcgis_not_json", source=source, url=address),
            details={"url": address, "reason": "not_json"},
        ) from exc
    if not isinstance(payload, dict) or "error" in payload:
        error = payload.get("error") if isinstance(payload, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        text = str(error.get("message") or "") if isinstance(error, dict) else ""
        raise ObserwatorConnectionError(
            message(
                "fetch.arcgis_error",
                source=source,
                code=code,
                text=text[:200],
                url=address,
            ),
            details={
                "url": address,
                "reason": "provider_error",
                "provider_code": code,
                "provider_text": text[:200],
            },
        )
    return answer, payload


def _arcgis_run(
    client: httpx.Client,
    url: str,
    *,
    where: str,
    geometry: bool,
    source: str,
    cancel: Cancel | None,
) -> tuple[list[ArcgisAnswer], object, object, int]:
    """One run of `arcgis_pages`: its answers, the counts before and after, the rows."""
    count = {"where": where, "returnCountOnly": "true", "f": "json"}
    answer, payload = arcgis_query(client, url, count, source=source, cancel=cancel)
    answers, before, rows = [answer], payload.get("count"), 0
    while True:
        form = {
            "where": where,
            "outFields": "*",
            "orderByFields": "OBJECTID",
            "resultOffset": str(rows),
            "resultRecordCount": str(ARCGIS_PAGE),
            "returnGeometry": "true" if geometry else "false",
            "f": "json",
        }
        if geometry:
            form["outSR"] = "4326"
        answer, payload = arcgis_query(client, url, form, source=source, cancel=cancel)
        answers.append(answer)
        features = payload.get("features")
        if not isinstance(features, list):
            raise ObserwatorConnectionError(
                message("fetch.arcgis_not_page", source=source, url=answer.address),
                details={"url": answer.address, "reason": "provider_error"},
            )
        rows += len(features)
        if not features or (
            len(features) < ARCGIS_PAGE and not payload.get("exceededTransferLimit")
        ):
            break
    answer, payload = arcgis_query(client, url, count, source=source, cancel=cancel)
    answers.append(answer)
    return answers, before, payload.get("count"), rows


def arcgis_pages(
    client: httpx.Client,
    url: str,
    /,
    *,
    where: str = "1=1",
    geometry: bool = False,
    source: str,
    cancel: Cancel | None = None,
) -> list[ArcgisAnswer]:
    """
    Every row of an ArcGIS layer or table in one run, as it came (ADR-035 W4).

    The count (``returnCountOnly``) before, the pages in ``OBJECTID`` order by
    ``resultOffset``, `ARCGIS_PAGE` rows each, until a page is short, then the count
    after; each a paced POST (`arcgis_query`). A run whose counts differ from each
    other or from the rows read is asked once again; a second such run fails and
    nothing of it may be written.

    Parameters
    ----------
    client : httpx.Client
        The client of the run.
    url : str
        The ``…/MapServer/<layer>/query`` URL.
    where : str, optional
        The query's clause; every row by default.
    geometry : bool, optional
        Whether the rows carry their geometry, asked in WGS84 (``outSR=4326``).
    source : str
        The server's name in the texts of a failure.
    cancel : callable or None, optional
        Polled before each request.

    Returns
    -------
    list of ArcgisAnswer
        The answers of the complete run in order: the count before, the pages and
        the count after.

    Raises
    ------
    ObserwatorConnectionError
        ``source_unavailable``: a query failed (`arcgis_query`), an answer was no
        page, or the rows changed during both runs (``details.reason``
        ``count_changed``, with ``before``, ``after`` and ``rows``).
    ObserwatorCancelledError
        If ``cancel`` returned True.
    """
    before: object = None
    after: object = None
    rows = 0
    for _ in range(2):
        answers, before, after, rows = _arcgis_run(
            client, url, where=where, geometry=geometry, source=source, cancel=cancel
        )
        if before == after == rows:
            return answers
    raise ObserwatorConnectionError(
        message(
            "fetch.arcgis_count_changed", url=url, before=before, after=after, rows=rows
        ),
        details={
            "url": url,
            "reason": "count_changed",
            "before": before,
            "after": after,
            "rows": rows,
        },
    )
