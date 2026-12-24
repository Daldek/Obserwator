"""
The GUI's Starlette app: the page, its private API and its admin panel.

The private API answers GET and HEAD, ``POST api/feedback`` and ``POST
api/files/table/{code}``; the admin panel is
``admin/`` with ``api/admin/…`` (Nogat DEV-15.13, `obserwator.gui._admin`). Routes are
relative to the page, so the app works at ``/`` and mounted under any prefix (ADR-013
D4). They serve this GUI only: no ``/api/v1``, no OpenAPI, no stability promise (a
deviation from AGI-6.1 recorded in ``CLAUDE.md``). Every parameter is checked before
the data root or Hydrolog is touched; an error is ``obserwator-error/1`` with the
registry's status, in the page's language, without server paths. ``health`` answers an
uptime monitor (Nogat DEV-15.21), never limited nor counted.
"""

from __future__ import annotations

import asyncio
import contextlib
import csv
import functools
import io
import ipaddress
import logging
import mimetypes
import re
import shlex
import shutil
import tempfile
import weakref
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Iterable,
    Mapping,
    Sequence,
)
from datetime import UTC, date, datetime
from functools import partial
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote, urlencode, urlsplit

from anyio import CapacityLimiter, to_thread
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

import obserwator
from obserwator import _environment as environment
from obserwator._borders import CZECHIA, POLAND
from obserwator._file_names import (
    analyses_file_name,
    catchment_file_name,
    pmaxtp_file_name,
    series_file_name,
    stations_file_name,
    table_file_name,
)
from obserwator._http_headers import security_headers
from obserwator._version import __version__
from obserwator.attribution import (
    Attribution,
    Origin,
    attribution,
    border_origin,
    dataset_origin,
    dataset_origins,
    fillable,
    filled,
    fills,
    origins,
    provider_origin,
)
from obserwator.captures import publication
from obserwator.config import check_credentials
from obserwator.datasets import (
    _CATALOG_DATASETS,
    KINDS,
    Kind,
    ProviderDescriptor,
    datasets,
    get_dataset,
    get_provider,
    monthly_series,
    providers,
)
from obserwator.exceptions import ObserwatorError
from obserwator.gui import _params as params
from obserwator.gui import _tables as tables
from obserwator.gui._admin import (
    admin_feedback,
    admin_not_found,
    admin_page,
    admin_report,
    admin_stats,
    admin_status,
)
from obserwator.gui._analyses import PROCESSES, TIMEOUT_S, Analyses, definition_of
from obserwator.gui._catchments import (
    CatchmentFormat,
    ServedCatchments,
    catchment_document,
    catchment_file,
    screen_lines,
)
from obserwator.gui._config import GuiConfig
from obserwator.gui._feedback import Feedback, _same_origin, post_feedback, read_body
from obserwator.gui._http import (
    GuiError,
    attachment,
    clean,
    dumps,
    error_body,
    error_response,
    etag_of,
    hide_paths,
    json_response,
    not_modified,
    page_lang,
    prebuilt_response,
)
from obserwator.gui._live import (
    CURRENT_PROVIDER,
    PMAXTP_METHODS,
    CurrentData,
    LiveTail,
    Pmaxtp,
    PmaxtpMethod,
    hydro_points,
    iso_utc,
    meteo_points,
    synop_indices,
    synop_record,
    utc_hour,
    utc_now,
)
from obserwator.gui._page import Site, WebFiles
from obserwator.gui._root import (
    ANALYSES_SLOTS,
    DataRoot,
    Held,
    Snapshot,
    StationsFormat,
    profile_datasets,
    record_years,
    series_datasets,
    served_providers,
)
from obserwator.gui._state import GuiState
from obserwator.gui._stripes import stripes as stripes_prototype
from obserwator.gui._terms import terms_page
from obserwator.gui._traffic import HEALTH, Traffic, TrafficState, client_of, is_admin
from obserwator.instance import Instance
from obserwator.messages import LANGS, Lang, localize, message
from obserwator.messages.gui import MESSAGES as TEXTS
from obserwator.nogat_logging import AccessLog, ServerLog
from obserwator.store import read_meta
from obserwator.store.catalog import _catalog_lines as _catalog_attribution
from obserwator.store.catchments import FORMATS as CATCHMENT_FORMATS
from obserwator.store.reader import CATCHMENTS_PROVIDER
from obserwator.store.series import _version_lines
from obserwator.store.types import StationFeature
from obserwator.use_records import (
    USE_RECORDS_FILE,
    Use,
    UseRecords,
    station_analyses_key,
)

LOG = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent / "web"
DATA = Path(obserwator.__file__).resolve().parent / "_data"
BORDERS = {name: DATA / name for name in (POLAND, CZECHIA)}
"""The packaged borders, the map's background without a basemap (ADR-013 D8, ADR-018)."""
SESSION_SCHEMA = "obserwator-gui-session/1"
HANDOFF_SCHEMA = "nogat-handoff/1"
SERIES_SCHEMA = "hydrolog-series/1"
HYDRO_DAILY = ("pl.imgw.hydro_daily", "cz.chmu.hydro_daily")
PMAXTP_TABLES = ("ks", "sg", "rb")
SERIES_FORMATS: tuple[str, ...] = ("csv", "json", "parquet")
"""The formats of a station's series file (`export_series`, ADR-014)."""
STATIONS_FORMATS: tuple[str, ...] = ("geojson", "csv")
"""The formats of the stations file (`export_stations`, ADR-014)."""
ANALYSES_FORMATS: tuple[str, ...] = ("json", "csv")
"""The formats of a station's stored analyses (`export_analyses`, ADR-016)."""
READERS = 4
"""Blocking reads of the data root running at a time (ADR-013 D5)."""
PROVIDER_ORIGINS: Mapping[str, tuple[Origin, ...]] = {
    provider.id: provider.adapter.origins for provider in providers()
}
"""The origins of each provider's data (``obserwator.attribution``), a provider fed by
files among them (ADR-033), dropped when the deployment does not serve it (ADR-025,
`served_providers`); PMAXTP's follows ``pmaxtp``, the borders' stay."""
STRIP_ORIGINS: tuple[Origin, ...] = ("cmems",)
"""The origins whose lines the kit's strip shows though it does not know them itself
(its S, P, C, W, G and Z): Copernicus Marine's CM (Nogat DEV-20.14, ADR-047), declared
in the session's ``screen_lines`` while the deployment serves it."""
LOGO_CSP = "sandbox; default-src 'none'"
"""The operator's logo's own policy (ADR-025 D8): an SVG opened by itself runs nothing."""
SEXT = {
    "csv": "text/csv; charset=utf-8",
    "json": "application/json",
    "parquet": "application/vnd.apache.parquet",
    "geojson": "application/geo+json",
    "gpkg": "application/geopackage+sqlite3",
}
QUIET = (
    r"^/(css|src|vendor|nogat|data|guide|v)/|^/(admin/)?theme-init\.js$"
    r"|^/terms\.html$"
    r"|^/(favicon\.ico|robots\.txt|apple-touch-icon(-precomposed)?\.png)$"
    r"|^/instrukcja(/|$)|^/regulamin\.html$"
)
"""The static content of the access log (Nogat DEV-12.5), paths at the origin's root: the
page's files, the admin page's script, the packaged borders, the guide and the regulamin,
the same for every client, are logged only when answered with 400 or more; so are the
guide's and the regulamin's former paths, which answer `moved`'s 308 (ADR-042)."""

Handler = Callable[[Request], Awaitable[Response]]


def _gui(request: Request) -> GuiState:
    state: GuiState = request.app.state.gui
    return state


def _route(handler: Handler) -> Handler:
    """A handler whose errors become the error document (ADR-013 D4)."""

    async def wrapped(request: Request) -> Response:
        try:
            return await handler(request)
        except (GuiError, ObserwatorError) as exc:
            return error_response(request, exc, _gui(request).directories())

    wrapped.__name__ = handler.__name__
    wrapped.__doc__ = handler.__doc__
    return wrapped


# --- the instance (ADR-025) ------------------------------------------------------------


def _instance(request: Request) -> Instance | None:
    return _gui(request).config.instance


def served_origins(instance: Instance | None) -> tuple[Origin, ...]:
    """
    The origins of the data a deployment serves.

    Those of the packaged providers and borders, then those of the providers fed by
    files (`obserwator.attribution.origins`, ADR-033), in the order of their lines,
    without those of a provider the deployment does not serve (`served_providers`)
    and, on an instance with ``pmaxtp = "off"``, without PMAXTP's.
    """
    served = served_providers(instance)
    dropped: set[str] = {
        origin
        for provider, kept in PROVIDER_ORIGINS.items()
        if provider not in served
        for origin in kept
    }
    if instance is not None and not instance.pmaxtp:
        dropped.add("pmaxtp")
    return tuple(origin for origin in origins() if origin not in dropped)


def _needs_current(handler: Handler) -> Handler:
    """A route of IMGW-PIB's current data: ``not_found`` before any request when it is off (ADR-025 D4)."""

    async def wrapped(request: Request) -> Response:
        instance = _instance(request)
        if instance is not None and not instance.serves(CURRENT_PROVIDER):
            raise GuiError(
                "not_found",
                message("instance.not_served", provider=CURRENT_PROVIDER),
                details={"reason": "not_served"},
            )
        return await handler(request)

    functools.update_wrapper(wrapped, handler)
    return wrapped


def _needs_pmaxtp(handler: Handler) -> Handler:
    """
    A route of PMAXTP: ``not_found`` before any request with ``pmaxtp = "off"`` (ADR-025 D4).

    With ``area_mode = "clip"`` a point outside the area is ``not_found`` too.
    """

    async def wrapped(request: Request) -> Response:
        instance = _instance(request)
        if instance is not None and not instance.pmaxtp:
            raise GuiError(
                "not_found",
                message("instance.pmaxtp_off"),
                details={"reason": "pmaxtp_off"},
            )
        if instance is not None and instance.clips:
            _, latitude, longitude = _pmaxtp_query(request.query_params)
            if not instance.keeps_point(longitude, latitude):
                raise GuiError(
                    "not_found",
                    message(
                        "instance.outside_area", latitude=latitude, longitude=longitude
                    ),
                    details={"option": "latitude", "reason": "outside_area"},
                )
        return await handler(request)

    functools.update_wrapper(wrapped, handler)
    return wrapped


def _inside(request: Request, points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The current points an instance serves: with ``clip``, those inside its area."""
    instance = _instance(request)
    if instance is None or not instance.clips:
        return points
    return [p for p in points if instance.keeps_point(p.get("lon"), p.get("lat"))]


_STARTS: dict[
    tuple[str, str], tuple[str, tuple[float, float, float, float] | None]
] = {}
"""The start view of each instance and station layer, worked out once (ADR-025 D6)."""


def _start(
    instance: Instance, snapshot: Snapshot
) -> tuple[str, tuple[float, float, float, float] | None]:
    """
    Where the map starts: `Instance.start` of the snapshot's stations, once per layer.

    A start view that holds no station falls back to ``all`` with one warning.
    """
    key = (instance.key, snapshot.layer_etag)
    found = _STARTS.get(key)
    if found is None:
        found = instance.start(snapshot.features)
        if found[0] != instance.start_view:
            LOG.warning("%s", message("instance.empty_start", view=instance.start_view))
        if len(_STARTS) > 16:
            _STARTS.clear()
        _STARTS[key] = found
    return found


def _instance_document(
    instance: Instance | None, snapshot: Snapshot
) -> dict[str, Any] | None:
    """
    What the page needs of the instance (ADR-025 D7): never a path of the server.

    ``title``, ``logo`` (the address of `logo` or null), ``featured`` (a provider or
    null), ``others_opacity`` (the opacity of the other providers' stations while they
    are faded), ``providers`` (the state of each provider served, `served_providers`,
    the featured one first),
    ``start`` (``view`` and ``box`` [west, south, east, north] or null for the whole
    data set), ``area`` (``mode``, ``box``, ``bounds`` of the map in ``clip`` and the
    address of its ``outline``, `area_outline`) and whether ``pmaxtp`` and the
    ``current`` data are served; null without ``[obserwator.instance]`` (also while
    the servers' own filter only leaves out the providers off by default, ADR-034).
    """
    if instance is None or not instance.declared:
        return None
    view, box = _start(instance, snapshot) if snapshot.error is None else ("all", None)
    area = instance.area
    return {
        "title": instance.title,
        "logo": None if instance.logo is None else "api/logo",
        "featured": instance.featured,
        "others_opacity": instance.others_opacity,
        "providers": {
            provider: instance.providers[provider]
            for provider in served_providers(instance)
        },
        "start": {"view": view, "box": None if box is None else list(box)},
        "area": None
        if area is None
        else {
            "mode": area.mode,
            "box": list(area.box),
            "bounds": list(area.bounds) if area.clips else None,
            "outline": "api/area",
        },
        "pmaxtp": instance.pmaxtp,
        "current": instance.serves(CURRENT_PROVIDER),
    }


_LIMITERS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, CapacityLimiter] = (
    weakref.WeakKeyDictionary()
)
"""The limiter of the blocking reads of each event loop (each server)."""


async def _thread[T](function: Callable[[], T]) -> T:
    """Run a blocking read in a worker thread, at most `READERS` at a time (ADR-013 D5)."""
    loop = asyncio.get_running_loop()
    limiter = _LIMITERS.get(loop)
    if limiter is None:
        limiter = _LIMITERS[loop] = CapacityLimiter(READERS)
    return await to_thread.run_sync(function, limiter=limiter)


_LIVE_LIMITERS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, CapacityLimiter
] = weakref.WeakKeyDictionary()
"""The one live request of each event loop (each server): a station's live tail."""


async def _live_thread[T](function: Callable[[], T]) -> T:
    """
    Run a live request in a worker thread, one at a time, apart from the reads.

    A provider's slow answer then holds one thread and none of the `READERS`: the
    requests behind it wait without a thread.
    """
    loop = asyncio.get_running_loop()
    limiter = _LIVE_LIMITERS.get(loop)
    if limiter is None:
        limiter = _LIVE_LIMITERS[loop] = CapacityLimiter(1)
    return await to_thread.run_sync(function, limiter=limiter)


def _etag(request: Request, *parts: object) -> str:
    """A strong ETag of an answer of this server's run: what it was made from (ADR-013 D5)."""
    return etag_of(_gui(request).boot, *parts)


def _used(
    request: Request, response: Response, use: Use, *keys: str | None
) -> Response:
    """
    ``response``, counted in the records of use when it serves data (``200``).

    Each key, a dataset's or a provider's analyses' (`obserwator.use_records`), is one
    use of a provider that keeps records of use (Copernicus Marine's licence 2.6,
    ADR-047); a ``304`` or another key is not counted.
    """
    if response.status_code == 200:
        records = _gui(request).use_records
        for key in keys:
            if key is not None:
                records.count(key, use)
    return response


def _snapshot(request: Request) -> Snapshot:
    snapshot = _gui(request).root.snapshot()
    if snapshot.error is not None:
        raise snapshot.error
    return snapshot


def _station(request: Request, snapshot: Snapshot, value: str | None = None) -> str:
    code = params.station(value if value is not None else request.path_params["code"])
    if code not in snapshot.features:
        raise GuiError(
            "not_found",
            message("gui.errors.no_station", station=code),
            details={"option": "station", "value": code},
        )
    return code


def _dataset(request: Request, snapshot: Snapshot) -> str:
    """The dataset of the address, one whose series the root holds; else ``not_found``."""
    dataset: str = request.path_params["dataset"]
    if dataset not in snapshot.series:
        shown = dataset[: params.MAX_TEXT]
        raise GuiError(
            "not_found",
            message("gui.errors.no_dataset", dataset=shown),
            details={
                "option": "dataset",
                "value": shown,
                "allowed": list(snapshot.series),
            },
        )
    return dataset


def _held(request: Request, snapshot: Snapshot, dataset: str) -> str:
    """The station of the address, held by the dataset's series; else ``not_found``."""
    code = _station(request, snapshot)
    if code not in snapshot.series[dataset].stations:
        raise GuiError(
            "not_found",
            message("gui.errors.no_series", station=code, dataset=dataset),
            details={"option": "station", "value": code},
        )
    return code


def _station_origins(
    provider: str,
    properties: Mapping[str, Any],
    *,
    location: bool,
    details: bool = False,
) -> Attribution:
    """
    The lines of what is shown of a station from its catalog.

    Its provider's; with its location, those of the packaged border the catalog
    checked it against (ADR-018) and hydro.imgw.pl's for a location taken from there;
    with its details, hydro.imgw.pl's for an IMGW-PIB station whose catalog feature
    carries them (``details_source``, ADR-021).
    """
    adapter = get_provider(provider).adapter
    lines = attribution(
        provider_origin(provider),
        *adapter.station_origins(properties, location=False, details=details),
    )
    if not location:
        return lines
    border = border_origin(provider)
    return lines | attribution(
        *(() if border is None else (border,)),
        *adapter.station_origins(properties, location=True, details=False),
    )


def _served_w(
    snapshot: Snapshot, dataset: str, *, labels: Iterable[str] | None = None
) -> Attribution:
    """
    The filled lines the served versions of a dataset's series hold: PIG-PIB's W, L.

    PIG-PIB's W names the years and days of each version (ADR-035) and CAMELS-PL's L
    the release it was built from (ADR-036), so their lines are those the current
    versions were written with (`_version_lines`): of an hourly series the months
    whose labels ``labels`` gives, every month without it. Every other dataset gives
    none (its lines are its origins'). Reads ``series.json`` once per version
    (`_held_lines`): call it in a worker thread.
    """
    descriptor = get_dataset(dataset)
    served = snapshot.series.get(dataset)
    if served is None or not fillable(descriptor.license.attribution):
        return Attribution()
    if served.months:
        chosen = None if labels is None else frozenset(labels)
        paths = tuple(
            month.version.path
            for month in served.months
            if chosen is None or month.version.label in chosen
        )
    else:
        paths = (served.version.path,)
    return _held_lines(descriptor.key, paths) if paths else Attribution()


@functools.lru_cache(maxsize=64)
def _held_lines(dataset: str, paths: tuple[Path, ...]) -> Attribution:
    """The lines series versions hold (`_version_lines`), read once: none ever changes."""
    return _version_lines(get_dataset(dataset), paths)


def _catalog_w(snapshot: Snapshot, provider: str) -> Attribution:
    """
    The filled W or L of a provider's current catalog: PIG-PIB's, CAMELS-PL's.

    PIG-PIB's W names the years and days of the station sources its catalog was built
    from (ADR-035), CAMELS-PL's L the release (ADR-036), as the catalog's sidecar
    records them (``extra.catalog``) and as ``stations find`` and the stations file
    fill them; it joins the provider's lines, where the filled line takes the place of
    the table's. Every other provider gives none. Reads the sidecar once per version
    (`_held_catalog_w`): call it in a worker thread.
    """
    version = snapshot.catalogs.get(provider)
    if version is None or not fillable(get_provider(provider).license.attribution):
        return Attribution()
    return _held_catalog_w(provider, version.path)


@functools.lru_cache(maxsize=16)
def _held_catalog_w(provider: str, path: Path) -> Attribution:
    """The filled W or L of a catalog version (`_catalog_w`), read once: none ever changes."""
    sources = cast("list[dict[str, Any]]", read_meta(path).extra.get("catalog") or ())
    lines = _catalog_attribution(get_provider(provider), {}, sources=sources)
    return Attribution(filled(lines.attribution))


def _joined_lines(snapshot: Snapshot, code: str) -> dict[str, Attribution]:
    """
    The lines of each catalog joined to a station (ADR-036), by its provider in lower case.

    A provider whose catalog joins another's stations (`ProviderAdapter.joins`:
    CAMELS-PL's attributes, ``camels``) adds its groups to the station's properties
    (`DataRoot`); their lines are those of its current catalog's data (CAMELS-PL's and
    E-OBS's), its L filled with the release the catalog was built from, without the
    border's: the station keeps its own location. Reads the sidecar once per version
    (`_held_joined_lines`): call it in a worker thread.
    """
    return {
        provider.lower(): _held_joined_lines(provider, snapshot.catalogs[provider].path)
        for provider, codes in snapshot.joined.items()
        if code in codes
    }


@functools.lru_cache(maxsize=16)
def _held_joined_lines(provider: str, path: Path) -> Attribution:
    """The lines of a joined catalog's version (`_joined_lines`), read once."""
    descriptor = get_provider(provider)
    own = descriptor.adapter.dataset_origins(_CATALOG_DATASETS[provider])
    lines = attribution(*(own or (provider_origin(provider),)))
    return lines | _held_catalog_w(provider, path)


# --- the session and the texts ------------------------------------------------------


def _without_release(
    snapshot: Snapshot, shown: Sequence[ProviderDescriptor]
) -> frozenset[str]:
    """
    The providers shown whose line names a release the data root holds none of.

    CAMELS-PL's L cites the exact release its data come from (ADR-036): without a
    catalog or a series of it in the root nothing fills it, so the provider holds no
    data. Such a provider is not listed, and its L, which would show only the table's
    placeholders, is never served (#8, as `commands._found_w` gives no L without a
    root). PIG-PIB's W is not such a line: a product fills it with the days of its own
    data (ADR-035).
    """
    return frozenset(
        provider.id
        for provider in shown
        if fills(provider.license.attribution) == "L"
        and provider.id not in snapshot.catalogs
        and not any(get_dataset(key).provider == provider.id for key in snapshot.series)
    )


def _session_datasets(
    shown: Sequence[ProviderDescriptor], lang: Lang, *, e_obs: bool = False
) -> dict[str, dict[str, object]]:
    """
    The series datasets the GUI serves of the providers shown, then the profiles it names.

    In the registry's order; the profile datasets (Copernicus Marine's, ADR-047) are
    never served, the page names them by their titles.

    Each with its provider, the kind of its stations, its time step (``time_unit``),
    its tier, whether its series are unverified as a whole (``unverified``: a tier other
    than ``verified`` and, of an hourly series, every input of that one tier, as
    PIG-PIB's automatic hours; an hourly series of several tiers names each hour's own,
    ADR-031), whether its values are a model's output (``model_output``: CAMELS-PL's
    simulations, `ProviderAdapter.model_output`, ADR-036) and its title and short label
    in ``lang`` without the words of its tier, which the page labels itself: the GUI
    catalog's (``words.dataset.<key>``), or, for a provider fed by files, which the
    catalog cannot know, its provider file's (ADR-033). A series of a private source
    is not served, nor one under the E-OBS data policy without ``e_obs``
    (`series_datasets`).
    """
    texts = _texts(lang)["texts"]
    served = {provider.id for provider in shown}
    found: dict[str, dict[str, object]] = {}
    for key in (*series_datasets(e_obs), *profile_datasets()):
        descriptor = get_dataset(key)
        if descriptor.provider not in served:
            continue
        adapter = get_provider(descriptor.provider).adapter
        file = adapter.provider_file
        slug = key.replace(".", "_")
        if file is None or descriptor.kind is None:
            title = texts.get(
                f"words.dataset.{slug}.title", localize(descriptor.title, lang)
            )
            short = texts.get(f"words.dataset.{slug}.short", key)
        else:
            # A provider file's stations are of the land (`FileFedAdapter.kinds`)
            kind = descriptor.kind
            assert kind != "sea"
            title = localize(file.dataset_title(kind), lang)
            short = message("provider_files.short_daily", lang=lang)
        inputs = {get_dataset(item).tier for item in descriptor.inputs or ()}
        found[key] = {
            "provider": descriptor.provider,
            "kind": descriptor.kind,
            "step": descriptor.time_unit,
            "tier": descriptor.tier,
            "unverified": descriptor.tier != "verified"
            and (descriptor.time_unit != "hour" or inputs == {descriptor.tier}),
            "model_output": key in adapter.model_output,
            "title": str(title),
            "short": str(short),
        }
    return found


@_route
async def session(request: Request) -> Response:
    """
    ``obserwator-gui-session/1``: versions, the data root, providers, base maps, menus.

    ``providers`` describes each provider for the page (names, its country as an ISO
    3166-1 alpha-2 code, the prefix of its keys, the families of its stations
    (``kinds``), the origins of its lines and of the border its stations were checked
    against, the class of its source (``state`` or ``other``, ADR-034 D12), the
    notice in the page's language of a source of the class
    ``other`` and of PIG-PIB, null for IMGW-PIB and ČHMÚ, and ``joins``, the provider
    whose stations its catalog describes, CAMELS-PL's IMGW-PIB, ADR-036, null for any
    other) and ``datasets`` each series dataset served (`_session_datasets`), so the
    page names no provider; ``attribution`` holds the lines of each origin
    (PIG-PIB's W and CAMELS-PL's L filled as its current catalog's, `_catalog_w`),
    their order, the ``fillable`` formulas among them whose filled lines take their
    place (ADR-035, ADR-036) and the ``screen_lines`` the kit's strip
    shows beside its own (each provider fed by files: its line, Nogat kit 1.2.0,
    ADR-033; the catchments' L in short and LP; CM while Copernicus Marine is served,
    `STRIP_ORIGINS`). No line or formula with the table's
    placeholders of a release (``<version>``, ``<year>``, ``<doi>``) is served: a
    provider whose L no release of the root fills is not in ``providers``, nor are its
    origins, but where the root holds catchments their filled L stands for that L, in
    its origin's lines and in ``order`` (`_without_release`, #8). ``root.analyses``
    names the providers whose stations an analysis applies to (`ANALYSES_SLOTS`);
    ``root.profiles`` the current profiles of each profile dataset (Copernicus
    Marine's, ADR-047: their version and how many stations they hold), which the GUI
    names and never draws; ``root.catchments`` the current CAMELS-PL catchments
    (ADR-037: their version, ``release`` and the ``provider`` whose hydrological
    stations have them), null without any or on an instance that does not serve that
    provider. On an instance (ADR-025) only what it serves: its providers (the
    featured one first), their datasets, the origins of their lines (the featured
    provider's lines first in ``order``) and ``instance`` (`_instance_document`); null
    without one.
    """
    params.only(request.query_params, ())
    state = _gui(request)
    snapshot = await _thread(state.root.snapshot)
    lang = page_lang(request)
    hydrolog = (
        await _thread(state.analyses.hydrolog_version)
        if state.analyses.can_compute
        else None
    )
    config = state.config
    instance = config.instance
    served = served_origins(instance)
    first = (
        Attribution()
        if instance is None or instance.featured is None
        else attribution(provider_origin(instance.featured))
    )
    every_shown = tuple(
        get_provider(provider) for provider in served_providers(instance)
    )
    # CAMELS-PL without a release in the root: not listed, no line of its L (#8)
    empty = _without_release(snapshot, every_shown)
    shown = tuple(provider for provider in every_shown if provider.id not in empty)
    e_obs = instance is not None and instance.e_obs
    datasets_shown = await _thread(lambda: _session_datasets(shown, lang, e_obs=e_obs))
    catalog_w = await _thread(
        lambda: {
            provider_origin(provider.id): _catalog_w(snapshot, provider.id)
            for provider in shown
        }
    )
    # The catchments follow their provider (ADR-037): none on an instance without it
    catchments = (
        snapshot.catchments
        if instance is None or instance.serves(CATCHMENTS_PROVIDER)
        else None
    )
    held = (
        None
        if catchments is None
        else await _thread(lambda: _readable_catchments(state, snapshot))
    )
    # An L no release of the root fills (#8): the catchments' filled L stands for it
    # (ADR-037), else the origins whose lines hold it and the provider's other origins
    # are not listed
    unfilled = {get_provider(provider).license.attribution for provider in empty}
    standing = Attribution(() if held is None else filled(held.index.lines.attribution))

    def stood_for(origin: Origin) -> bool:
        """Whether the catchments' filled L stands for the unfilled L of an origin."""
        return bool(standing) and bool(unfilled & set(attribution(origin).attribution))

    without = {origin for provider in empty for origin in PROVIDER_ORIGINS[provider]}
    listed = tuple(o for o in served if o not in without or stood_for(o))
    every = attribution(*listed)

    def lines_of(origin: Origin) -> Attribution:
        """
        An origin's lines, a provider's with the filled W or L of its catalog.

        An L no release fills is the catchments' filled L, else it is left out (#8).
        """
        lines = attribution(origin)
        found = catalog_w.get(origin) or (standing if stood_for(origin) else None)
        lines = lines | found if found else lines
        return Attribution(
            tuple(line for line in lines.attribution if fills(line) != "L"),
            lines.terms_notice,
        )

    order = (
        line
        for given in (*first.attribution, *every.attribution)
        for line in (standing.attribution if given in unfilled else (given,))
    )

    document = {
        "schema": SESSION_SCHEMA,
        "version": {"obserwator": state.version, "hydrolog": hydrolog},
        "root": {
            "catalogs": {p: v.to_dict() for p, v in snapshot.catalogs.items()},
            "series": {
                key: {
                    **series.version.to_dict(),
                    "year_type": series.year_type,
                    "stations": len(series.stations),
                }
                for key, series in snapshot.series.items()
            },
            "profiles": {
                key: {**profiles.version.to_dict(), "stations": len(profiles.stations)}
                for key, profiles in snapshot.profiles.items()
            },
            "analyses": {
                provider: None
                if (version := snapshot.analyses.get(provider)) is None
                else {**version.to_dict(), "hydrolog": version.hydrolog}
                for provider in ANALYSES_SLOTS
                if instance is None or instance.serves(provider)
            },
            "catchments": None
            if catchments is None
            else {
                **catchments.to_dict(),
                "release": catchments.release,
                "provider": CATCHMENTS_PROVIDER,
            },
            "error": None
            if snapshot.error is None
            else hide_paths(error_body(snapshot.error, lang), state.directories()),
        },
        "providers": {
            provider.id: {
                "short_name": provider.short_name,
                "name": provider.name,
                "country": provider.country,
                "key_prefix": provider.key_prefix,
                "kinds": list(provider.adapter.kinds),
                "origin": provider_origin(provider.id),
                "border": border_origin(provider.id),
                "source_class": provider.source_class,
                "source_notice": None
                if (notice := provider.adapter.source_notice) is None
                else localize(notice, lang),
                "joins": provider.adapter.joins,
                **lines_of(provider_origin(provider.id)).fields(),
            }
            for provider in shown
        },
        "datasets": datasets_shown,
        "attribution": {
            "origins": {origin: lines_of(origin).fields() for origin in listed},
            "order": list(dict.fromkeys(order)),
            "terms_order": list(
                dict.fromkeys([*first.terms_notice, *every.terms_notice])
            ),
            "fillable": [
                line
                for line in every.attribution
                if fillable(line) and line not in unfilled
            ],
            "screen_lines": [
                *(
                    file.screen_line()
                    for provider in shown
                    if (file := provider.adapter.provider_file) is not None
                ),
                *([] if held is None else screen_lines(held)),
                *(
                    {"text": line}
                    for origin in STRIP_ORIGINS
                    if origin in listed
                    for line in attribution(origin).attribution
                ),
            ],
        },
        # The base maps the deployment allows, in the kit's catalogue's order and shape
        # (ADR-040): the page offers them in its legend and draws the chosen one
        "basemaps": [dict(entry) for entry in config.basemaps.entries],
        "gui": dict(config.gui),
        "terms": "terms.html" if state.terms is not None else None,
        "operator_email": (config.operator or {}).get("email")
        if state.terms is not None
        else None,
        "compute": {
            "available": state.analyses.can_compute,
            "hydrolog": hydrolog,
            "processes": PROCESSES,
            "timeout_s": TIMEOUT_S,
        },
        "instance": _instance_document(instance, snapshot),
    }
    return json_response(request, document)


@functools.cache
def _texts(lang: Lang) -> dict[str, Any]:
    """The area ``gui`` of the message catalog in ``lang``, made once."""
    return {
        "lang": lang,
        "texts": {key: getattr(text, lang) for key, text in TEXTS.items()},
    }


@_route
async def texts(request: Request) -> Response:
    """The area ``gui`` of the message catalog in one language (``lang``: pl or en)."""
    params.only(request.query_params, ("lang",))
    chosen = params.choice(request.query_params.get("lang"), "lang", LANGS, "pl")
    lang: Lang = "en" if chosen == "en" else "pl"
    return json_response(request, _texts(lang), etag=_etag(request, "texts", lang))


# --- stations and series --------------------------------------------------------------


@_route
async def stations(request: Request) -> Response:
    """
    The station layer: every station of the current catalogs and the series holding it.

    A request holding the layer's ETag gets ``304`` before anything is built; else the
    answer built and gzipped once per layer (`GuiState.layer`). Its lines are those of
    every station, PIG-PIB's W filled as its catalog's (`_catalog_w`).
    """
    params.only(request.query_params, ())
    snapshot = await _thread(lambda: _snapshot(request))
    etag = _etag(request, snapshot.layer_etag)
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged

    def build() -> dict[str, Any]:
        lines = Attribution()
        for feature in snapshot.features.values():
            lines = lines | _station_origins(
                feature.provider, feature.properties, location=True
            )
        for provider in dict.fromkeys(f.provider for f in snapshot.features.values()):
            lines = lines | _catalog_w(snapshot, provider)
        return {**snapshot.layer, **lines.fields()}

    bodies = await _thread(lambda: _gui(request).layer.bodies(etag, build))
    return prebuilt_response(request, bodies, etag)


@_route
async def station(request: Request) -> Response:
    """
    One station: its catalog properties, the series holding it and their lines.

    ``profiles`` names the profiles that hold a sea platform (ADR-047: each dataset with
    its version and, per variable, its depths, first and last hour with a record and
    values; `Snapshot.profiles_of`), which the GUI lists and never draws; the station's
    record (``first``, ``last``) spans its series and profiles. ``subdaily`` says
    whether ``api/station/{code}/subdaily`` serves the station's chart of „teraz” (ADR-030's step O6,
    `_hourly_chart`), so the page asks it only then. The lines of its catalog part fill
    PIG-PIB's W as its catalog's (`_catalog_w`), those of its series as their
    versions' (`_served_w`). A catalog joined to the station (CAMELS-PL's attributes,
    ``properties.camels``, ADR-036) adds its lines to the document's and as a part of
    their own, named by its provider in lower case (``attribution_parts.camels``,
    `_joined_lines`).
    """
    params.only(request.query_params, ())
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    feature = snapshot.features[code]
    props = dict(feature.properties)
    held = snapshot.datasets_of(code)
    profiled = snapshot.profiles_of(code)
    lon, lat = feature.geometry if feature.geometry else (None, None)
    own_w = await _thread(lambda: _catalog_w(snapshot, feature.provider))
    catalog = (
        _station_origins(feature.provider, props, location=True, details=True) | own_w
    )
    joined = await _thread(lambda: _joined_lines(snapshot, code))
    shown = catalog
    for lines in joined.values():
        shown = shown | lines
    # The analyses apply to the station's own series: a joined provider's series
    # (CAMELS-PL's, ADR-036) add their lines to „Dane” alone.
    series_lines = Attribution()
    results_lines = Attribution()
    if held:
        served = await _thread(
            lambda: [_served_w(snapshot, entry["dataset"]) for entry in held]
        )
        for entry, filled_lines in zip(held, served, strict=True):
            lines = attribution(*dataset_origins(entry["dataset"])) | filled_lines
            series_lines = series_lines | lines
            if entry["provider"] == feature.provider:
                results_lines = results_lines | lines
    chart = _serves_chart(feature)
    document = {
        "code": code,
        "provider": feature.provider,
        "lon": lon,
        "lat": lat,
        "properties": props,
        "datasets": held,
        "profiles": profiled,
        "subdaily": chart,
        **record_years([*held, *profiled]),
        **shown.fields(),
        "attribution_parts": {
            "catalog": catalog.fields(),
            "series": series_lines.fields() if held else None,
            "results": results_lines.fields() if held else None,
            **{name: lines.fields() for name, lines in joined.items()},
        },
    }
    _gui(request).traffic.count("stations_opened")
    return json_response(
        request, document, etag=_etag(request, "station", snapshot.key, code, chart)
    )


def _slice(
    document: Mapping[str, Any],
    variables: tuple[str, ...] | None,
    start: date | None,
    end: date | None,
) -> dict[str, Any]:
    """
    The rows of a series document between two dates, of some variables.

    The rows of an hourly series are its hours: those of the UTC days ``start`` to
    ``end``, each variable's runs of a tier cut to them.
    """
    dates: list[str] = document["dates"]
    first = (
        0
        if start is None
        else next(
            (i for i, d in enumerate(dates) if d[:10] >= start.isoformat()), len(dates)
        )
    )
    last = (
        len(dates)
        if end is None
        else next(
            (i for i, d in enumerate(dates) if d[:10] > end.isoformat()), len(dates)
        )
    )
    names = variables or tuple(document["values"])
    out = {
        key: value
        for key, value in document.items()
        if key
        not in ("dates", "hydro_year", "values", "flags", "period", "extremes", "tiers")
    }
    out["dates"] = dates[first:last]
    out["hydro_year"] = document["hydro_year"][first:last]
    out["units"] = {name: document["units"].get(name) for name in names}
    out["values"] = {name: document["values"][name][first:last] for name in names}
    out["flags"] = {
        name: [
            [row - first, flag]
            for row, flag in document["flags"][name]
            if first <= row < last
        ]
        for name in names
    }
    if "period" in document:
        out["period"] = document["period"][first:last]
        out["extremes"] = {
            key: values[first:last]
            for key, values in document["extremes"].items()
            if key.removesuffix("_precision").rsplit("_", 1)[0] in names
        }
    if "tiers" in document:
        out["tiers"] = {
            name: [
                [max(low, first) - first, min(high, last - 1) - first, tier]
                for low, high, tier in document["tiers"][name]
                if low < last and high >= first
            ]
            for name in names
        }
    return out


@_route
async def series(request: Request) -> Response:
    """A station's series of a dataset: dates, values (null = none) and flags."""
    query = request.query_params
    params.only(query, ("variables", "start", "end"))
    snapshot = await _thread(lambda: _snapshot(request))
    dataset = _dataset(request, snapshot)
    code = _held(request, snapshot, dataset)
    descriptor = get_dataset(dataset)
    variables = params.names(
        query.get("variables"), "variables", tuple(descriptor.variables)
    )
    start = params.iso_date(query.get("start"), "start")
    end = params.iso_date(query.get("end"), "end")
    if start is not None and end is not None and start > end:
        raise params.invalid(
            "start", start.isoformat(), "range", maximum=end.isoformat()
        )
    # An hourly series read from ``start`` reads only the months from it (ADR-047: a sea
    # platform's record reaches back to 1886)
    since = None if start is None else f"{start:%Y-%m}"
    document, base = await _thread(
        lambda: _gui(request).root.series_document(dataset, code, since=since)
    )
    lines = await _thread(lambda: _served_w(snapshot, dataset))
    body = {
        **_slice(document, variables, start, end),
        **(attribution(*dataset_origins(dataset)) | lines).fields(),
    }
    response = json_response(
        request, body, etag=_etag(request, base, variables, start, end)
    )
    return _used(request, response, "series", dataset)


# --- analyses ---------------------------------------------------------------------------


@_route
async def analyses(request: Request) -> Response:
    """The stored analyses of a station, each with the options a person may change."""
    params.only(request.query_params, ())
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    found = await _thread(lambda: state.analyses.list(code))
    document = {
        "station": code,
        "analyses": list(found),
        "compute": state.analyses.can_compute,
    }
    versions = sorted({str(item.get("analyses_version")) for item in found})
    return json_response(
        request,
        document,
        etag=_etag(
            request,
            "analyses",
            snapshot.key,
            code,
            versions,
            state.analyses.can_compute,
        ),
    )


@_route
async def analysis(request: Request) -> Response:
    """One analysis id of a station: the stored result, or one computed with the overrides."""
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    name = request.path_params["analysis"]
    overrides = state.analyses.overrides(name, params.single(request.query_params))
    result, etag = await state.analyses.get(
        snapshot, code, name, overrides, client=client_of(request)
    )
    if result["source"] == "computed":
        state.traffic.count("analyses_run")
    response = json_response(request, result, etag=_etag(request, etag))
    return _used(request, response, "analyses", station_analyses_key(code))


@_route
async def analysis_file(request: Request) -> Response:
    """One analysis id's result as a JSON file: the same document as `analysis`."""
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    name = request.path_params["analysis"]
    overrides = state.analyses.overrides(name, params.single(request.query_params))
    result, etag = await state.analyses.get(
        snapshot, code, name, overrides, client=client_of(request)
    )
    state.traffic.count("downloads")
    response = attachment(
        request,
        dumps(result, indent=2),
        filename=analyses_file_name(code, name, "json"),
        media_type="application/json",
        etag=_etag(request, etag),
    )
    return _used(request, response, "analyses", station_analyses_key(code))


@_route
async def analyses_file(request: Request) -> Response:
    """The stored analyses of a station as a file, made by `export_analyses` (CSV or JSON)."""
    query = request.query_params
    params.only(query, ("format", "analysis"))
    fmt = params.choice(query.get("format"), "format", ANALYSES_FORMATS, "json")
    name = query.get("analysis")
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    if name is not None:
        definition_of(name)
    stored = await _thread(lambda: state.analyses.list(code))
    if not stored:
        raise GuiError(
            "not_found",
            message("gui.errors.no_stored_analyses", station=code),
            details={"option": "station", "value": code},
        )
    if name is not None and name not in {item["analysis"] for item in stored}:
        await _thread(lambda: state.analyses.stored(code, name))  # withheld: it says so
        raise GuiError(
            "not_found",
            message("gui.errors.analysis_not_stored", analysis=name, station=code),
            details={
                "option": "analysis",
                "value": name,
                "allowed": [item["analysis"] for item in stored],
            },
        )
    version = stored[0].get("analyses_version")
    etag = _etag(request, "analyses-file", version, code, name, fmt)
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged
    body = await _thread(
        lambda: "".join(
            obserwator.export_analyses(
                root=state.config.root,
                station=code,
                analyses=None if name is None else [name],
                format="csv" if fmt == "csv" else "json",
            )
        ).encode("utf-8")
    )
    state.traffic.count("downloads")
    response = attachment(
        request,
        body,
        filename=analyses_file_name(code, name, fmt),
        media_type="text/csv" if fmt == "csv" else "application/json",
        etag=etag,
    )
    return _used(request, response, "analyses", station_analyses_key(code))


def _too_large(request: Request, exc: GuiError) -> Response:
    """The error answer of a table past a bound: its document with the status ``413``."""
    response = error_response(request, exc)
    response.status_code = 413
    return response


@_route
async def table_file(request: Request) -> Response:
    """
    A table of the station panel as a CSV file (`obserwator.gui._tables`).

    The page sends the table's id, its columns and cells and the analyses or datasets
    they come from; the name and the lines are the server's: `table_file_name`, the
    lines of those stored analyses (as `export_analyses` carries them) and of those
    datasets (as their series files). ``forbidden`` from another site,
    ``validation_error`` for a body not as `tables.parse_table` describes (``413``
    above `tables.BODY_MAX_BYTES`, or for a file above `tables.FILE_MAX_BYTES`),
    ``not_found`` for an analysis the station has not stored or a dataset it has no
    series of.
    """
    if not _same_origin(request):
        raise GuiError("forbidden", message("gui.errors.table_forbidden"))
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media != "application/json":
        raise GuiError(
            "validation_error",
            message("gui.errors.table_content_type"),
            details={"reason": "content_type"},
        )
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    body = await read_body(request, tables.BODY_MAX_BYTES)
    if body is None:
        return _too_large(
            request,
            GuiError(
                "validation_error",
                message(
                    "gui.errors.table_too_large", limit=tables.BODY_MAX_BYTES // 1024
                ),
                details={"reason": "too_large", "maximum": tables.BODY_MAX_BYTES},
            ),
        )
    # Reading a large body and writing its file take a second: never on the event loop
    table = await _thread(partial(tables.parse_table, body))
    lines = Attribution()
    if table.analyses:
        stored = await _thread(lambda: state.analyses.list(code))
        held = [item["analysis"] for item in stored]
        for name in table.analyses:
            if name not in held:
                raise GuiError(
                    "not_found",
                    message(
                        "gui.errors.analysis_not_stored", analysis=name, station=code
                    ),
                    details={"option": "analyses", "value": name, "allowed": held},
                )
        lines |= tables.lines_of(stored, table.analyses)
    for dataset in table.datasets:
        if (
            dataset not in snapshot.series
            or code not in snapshot.series[dataset].stations
        ):
            raise GuiError(
                "not_found",
                message("gui.errors.no_series", station=code, dataset=dataset),
                details={"option": "datasets", "value": dataset},
            )
        served = await _thread(partial(_served_w, snapshot, dataset))
        lines |= attribution(*dataset_origins(dataset)) | served
    try:
        body = await _thread(
            lambda: tables.table_csv(table.columns, table.rows, lines).encode("utf-8")
        )
    except GuiError as exc:
        return _too_large(request, exc)
    state.traffic.count("downloads")
    response = attachment(
        request,
        body,
        filename=table_file_name(code, table.table, "csv"),
        media_type=SEXT["csv"],
    )
    if table.analyses:
        _used(request, response, "analyses", station_analyses_key(code))
    return _used(request, response, "files", *table.datasets)


# --- catchments (ADR-037) ---------------------------------------------------------------


def _readable_catchments(
    state: GuiState, snapshot: Snapshot
) -> ServedCatchments | None:
    """
    The current catchments for the session: their lines and the strip's (`screen_lines`).

    None when the catchments cannot be read: the page still opens, and their routes
    answer the error.
    """
    try:
        return state.root.catchments(snapshot)
    except ObserwatorError:
        return None


async def _served_catchments(request: Request, snapshot: Snapshot) -> ServedCatchments:
    """The current catchments as the deployment serves them; else ``not_found``."""
    served = await _thread(lambda: _gui(request).root.catchments(snapshot))
    if served is None:
        raise GuiError(
            "not_found",
            message("gui.errors.no_catchments"),
            details={"option": "root", "reason": "no_catchments"},
        )
    return served


@_route
async def catchment(request: Request) -> Response:
    """
    A gauge's CAMELS-PL catchment: area, the gauges upstream, the map's outlines, files.

    The document of `catchment_document`: only the gauges upstream that the deployment
    serves (its instance's ``keep``), the outlines at the stored levels within
    `MAP_VERTICES`, the release and the catchments' lines (S, P, L and LP with RD).
    """
    params.only(request.query_params, ())
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    served = await _served_catchments(request, snapshot)
    version = snapshot.catchments
    assert version is not None
    etag = _etag(request, "catchment", snapshot.key, version.sha256, code)
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged
    document = await _thread(
        lambda: catchment_document(served, code, snapshot.features, version.to_dict())
    )
    return json_response(request, document, etag=etag)


@_route
async def catchment_file_route(request: Request) -> Response:
    """A gauge's CAMELS-PL catchment as a file, made by `export_catchments` (GeoJSON, GPKG)."""
    query = request.query_params
    params.only(query, ("format",))
    fmt = cast(
        "CatchmentFormat",
        params.choice(query.get("format"), "format", CATCHMENT_FORMATS, "geojson"),
    )
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    served = await _served_catchments(request, snapshot)
    served.summary(code)
    version = snapshot.catchments
    assert version is not None
    etag = _etag(request, "catchment-file", snapshot.key, version.sha256, code, fmt)
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged
    body = await _thread(lambda: catchment_file(served, code, fmt))
    state.traffic.count("downloads")
    return attachment(
        request,
        body,
        filename=catchment_file_name(code, fmt),
        media_type=SEXT[fmt],
        etag=etag,
    )


# --- current data and PMAXTP -------------------------------------------------------------


def _snapshot_times(snaps: Mapping[str, Any], lang: str) -> dict[str, Any]:
    return {
        name: {
            "fetched_at": snap.fetched_at,
            "error": None
            if snap.error is None
            else error_body(snap.error, lang)["message"],  # type: ignore[arg-type]
        }
        for name, snap in snaps.items()
    }


@_route
@_needs_current
async def current(request: Request) -> Response:
    """The points of „Pomiary bieżące”: IMGW-PIB's hydrological and meteorological stations."""
    params.only(request.query_params, ())
    live = _gui(request).current
    snaps = await _thread(partial(live.get_many, ("states", "hydro", "meteo")))
    if all(snap.items is None for snap in snaps.values()):
        error = next(
            (snap.error for snap in snaps.values() if snap.error is not None), None
        )
        raise error or GuiError("source_unavailable", message("gui.errors.no_current"))
    lang = page_lang(request)
    etag = _etag(request, "current", lang, {k: s.serial for k, s in snaps.items()})
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged
    document = {
        "source": CURRENT_PROVIDER,
        "snapshots": _snapshot_times(snaps, lang),
        "hydro": _inside(request, hydro_points(snaps["states"], snaps["hydro"])),
        "meteo": _inside(request, meteo_points(snaps["meteo"])),
        **attribution("imgw", "imgw_hydro").fields(),
    }
    return json_response(request, document, etag=etag)


@_route
@_needs_current
async def current_station(request: Request) -> Response:
    """One station's current values (IMGW-PIB only), with its synoptic report where paired."""
    params.only(request.query_params, ())
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    feature = snapshot.features[code]
    kind = feature.properties.get("kind")
    if kind not in ("hydro", "meteo"):
        # Current data are of hydrological and meteorological stations only: a groundwater
        # object (ADR-032) is refused as such, whoever provides it, and never taken for a
        # meteorological station
        raise GuiError(
            "not_found",
            message("gui.errors.no_current_kind"),
            details={"reason": "kind"},
        )
    if feature.provider != CURRENT_PROVIDER:
        raise GuiError(
            "not_found",
            message(
                "gui.errors.no_current_provider",
                provider=get_provider(feature.provider).short_name,
            ),
            details={"reason": "provider"},
        )
    live = _gui(request).current
    indices = synop_indices(snapshot.features)
    names = (
        ("hydro", "states")
        if kind == "hydro"
        else (("meteo", "synop") if code in indices else ("meteo",))
    )
    snaps = await _thread(partial(live.get_many, names))
    main = snaps[names[0]]
    if main.items is None:
        raise main.error or GuiError(
            "source_unavailable", message("gui.errors.no_current")
        )
    lang = page_lang(request)
    etag = _etag(
        request,
        "current-station",
        snapshot.key,
        code,
        lang,
        {k: s.serial for k, s in snaps.items()},
    )
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged
    document: dict[str, Any] = {
        "station": code,
        "kind": kind,
        "source": CURRENT_PROVIDER,
        "snapshots": _snapshot_times(snaps, lang),
        "record": main.items.get(code),
        **(
            attribution("imgw", "imgw_hydro")
            if kind == "hydro"
            else attribution("imgw")
        ).fields(),
    }
    if kind == "hydro":
        state = (snaps["states"].items or {}).get(code)
        document["state"] = state.get("water_state") if state else None
    elif "synop" in snaps:
        document["synop"] = synop_record(code, feature, indices, snaps["synop"])
    return json_response(request, document, etag=etag)


# --- the chart of „teraz” (ADR-030's step O6) -------------------------------------------


def _hourly_chart(feature: StationFeature) -> tuple[str, str | None]:
    """
    The hourly series and the live tail's dataset of a station's chart in „teraz” (ADR-030's step O6).

    Returns
    -------
    tuple of (str, str or None)
        The provider's hourly hydrological series (ADR-031) and the capture dataset of
        its adapter's live tail (`ProviderAdapter.live_source`; None without one).

    Raises
    ------
    GuiError
        ``not_found`` before any request: of a station of another kind than
        hydrological (``details.reason`` ``kind``; a groundwater object has no current
        chart, ADR-032), of a provider without an hourly series (``provider``), and of
        one whose series or live tail comes from a source set ``private`` (``private``:
        ADR-030 D5, the state in force read on every request).
    """
    if feature.properties.get("kind") != "hydro":
        raise GuiError(
            "not_found",
            message("gui.errors.no_chart_kind"),
            details={"reason": "kind"},
        )
    provider = get_provider(feature.provider)
    dataset = next(
        (
            descriptor.key
            for descriptor in datasets()
            if monthly_series(descriptor)
            and descriptor.provider == provider.id
            and descriptor.kind == "hydro"
        ),
        None,
    )
    if dataset is None:
        raise GuiError(
            "not_found",
            message("gui.errors.no_chart_provider", provider=provider.short_name),
            details={"reason": "provider"},
        )
    live = provider.adapter.live_source
    if any(publication(key) == "private" for key in (dataset, live) if key is not None):
        raise GuiError(
            "not_found",
            message("gui.errors.chart_private", station=feature.station_code),
            details={"reason": "private"},
        )
    return dataset, live


def _serves_chart(feature: StationFeature) -> bool:
    """Whether ``api/station/{code}/subdaily`` serves a station (`_hourly_chart`)."""
    try:
        _hourly_chart(feature)
    except GuiError:
        return False
    return True


def _newest_hour(held: Held | None) -> datetime | None:
    """The newest stored hour of a station's hourly series: the last with a value."""
    lasts = [] if held is None else [c.last for c in held.variables.values() if c.last]
    return datetime.fromisoformat(max(lasts)) if lasts else None


@_route
async def subdaily(request: Request) -> Response:
    """
    The hours of a station's chart in „teraz” (ADR-030's step O6): its hourly series and the live tail.

    ``stored``: the station's hours of the data root's hourly series (ADR-031) from
    00:00 UTC of the day ``from`` on, read from the months of that range only (every
    stored hour without ``from``), each variable's tiers as runs of rows, the months'
    versions and ``last``, its newest stored hour. ``live``: when that hour is older
    than the current one, the hours after it that the station's provider gives now
    (`LiveTail`: asked at most once per 10 minutes, the answers spooled), with their
    tier, when they came and the error of a failed request; null when nothing was
    asked. The lines are those of the tiers served and of the live tail. A station
    without the chart is ``not_found`` before any request (`_hourly_chart`).
    """
    query = request.query_params
    params.only(query, ("from",))
    start = params.iso_date(query.get("from"), "from")
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    feature = snapshot.features[code]
    dataset, live = _hourly_chart(feature)
    descriptor = get_dataset(dataset)
    names = tuple(descriptor.variables)
    series = snapshot.series.get(dataset)
    held = None if series is None else series.stations.get(code)
    since = _newest_hour(held)
    stored: dict[str, Any] = {
        "dates": [],
        "values": {name: [] for name in names},
        "flags": {name: [] for name in names},
        "tiers": {name: [] for name in names},
        "versions": [],
    }
    if held is not None:
        month = None if start is None else f"{start:%Y-%m}"
        document, _ = await _thread(
            lambda: state.root.series_document(dataset, code, since=month)
        )
        part = _slice(document, None, start, None)
        stored = {key: part[key] for key in stored}
    stored["last"] = None if since is None else iso_utc(since)
    tail = None
    if live is not None and (since is None or since < utc_hour(state.tail.now())):
        tail = state.tail.cached(feature.provider, code, since)
        if tail is None:
            tail = await _live_thread(
                partial(state.tail.get, feature.provider, code, since)
            )
    lang = page_lang(request)
    origins: list[Origin] = []
    tiers = {get_dataset(key).tier: key for key in descriptor.inputs or ()}
    shown = {tier for runs in stored["tiers"].values() for _, _, tier in runs}
    origins += [dataset_origin(tiers[tier]) for tier in shown if tier in tiers]
    recent: dict[str, Any] | None = None
    if tail is not None and live is not None:
        first = (
            None
            if start is None
            else datetime(start.year, start.month, start.day, tzinfo=UTC)
        )
        times, values = tail.hours_after(since, first)
        recent = {
            "dataset": live,
            "tier": get_dataset(live).tier,
            "dates": [iso_utc(moment) for moment in times],
            "values": {name: values.get(name, [None] * len(times)) for name in names},
            "hours": tail.hours,
            "fetched_at": tail.fetched_at,
            "error": None
            if tail.error is None
            else error_body(tail.error, lang)["message"],
        }
        if times:
            origins.append(dataset_origin(live))
    lines = attribution(*origins)
    if shown:
        lines |= await _thread(
            lambda: _served_w(snapshot, dataset, labels=stored["versions"])
        )
    body = {
        "station": code,
        "provider": feature.provider,
        "dataset": dataset,
        "from": None if start is None else start.isoformat(),
        "units": dict(descriptor.variables),
        "stored": stored,
        "live": recent,
        **lines.fields(),
    }
    etag = _etag(
        request,
        "subdaily",
        snapshot.key,
        code,
        start,
        lang,
        None if tail is None else tail.serial,
    )
    response = json_response(request, body, etag=etag)
    return _used(request, response, "series", dataset if stored["dates"] else None)


def _pmaxtp_query(query: Mapping[str, str]) -> tuple[PmaxtpMethod, float, float]:
    chosen = params.choice(query.get("method"), "method", PMAXTP_METHODS, "POT")
    method: PmaxtpMethod = "AMP" if chosen == "AMP" else "POT"
    latitude = params.number(query.get("latitude"), "latitude", minimum=-90, maximum=90)
    longitude = params.number(
        query.get("longitude"), "longitude", minimum=-180, maximum=180
    )
    if latitude is None or longitude is None:
        raise params.invalid(
            "latitude" if latitude is None else "longitude", None, "required"
        )
    return method, round(latitude, 4), round(longitude, 4)


async def _pmaxtp_document(
    request: Request, method: PmaxtpMethod, latitude: float, longitude: float
) -> dict[str, Any]:
    """
    PMAXTP of a point, its new points bounded (`obserwator.gui._live.PointCache`).

    Its thread is none of the `READERS`: a point waits for IMGW-PIB, and the reads of
    the data root never wait for a point.
    """
    return await to_thread.run_sync(
        partial(
            _gui(request).pmaxtp.get,
            method,
            latitude,
            longitude,
            client=client_of(request),
        )
    )


@_route
@_needs_pmaxtp
async def pmaxtp(request: Request) -> Response:
    """PMAXTP of a point: the three tables, IMGW-PIB's address of the answer, the lines."""
    params.only(request.query_params, ("latitude", "longitude", "method"))
    method, latitude, longitude = _pmaxtp_query(request.query_params)
    document = await _pmaxtp_document(request, method, latitude, longitude)
    return json_response(request, {**document, **attribution("pmaxtp").fields()})


def _spread(lines: list[str], rows: int) -> list[str]:
    """One line per cell from the first row down, the rest joined in the last (DEV-20.5)."""
    if rows <= 0:
        return []
    cells = lines[:rows] + [""] * max(0, rows - len(lines))
    if len(lines) > rows:
        cells[rows - 1] = "\n".join(lines[rows - 1 :])
    return cells


def pmaxtp_csv(document: Mapping[str, Any]) -> str:
    """
    PMAXTP of a point as CSV: a row per table and duration, a column per probability.

    The columns ``edition`` and ``fetched_at`` say which atlas the values are of and when
    they were fetched; ``attribution`` and ``terms_notice`` carry PMAXTP's lines one per
    cell from the first data row down (DEV-20.5). UTF-8, comma, decimal dot, CRLF.
    """
    probabilities = document["probabilities"]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(
        [
            "method",
            "latitude",
            "longitude",
            "table",
            "duration [min]",
            *(f"p={p}% [mm]" for p in probabilities),
            "edition",
            "fetched_at",
            "attribution",
            "terms_notice",
        ]
    )
    rows = [
        (table, duration)
        for table in PMAXTP_TABLES
        for duration in document["durations"]
    ]
    lines = attribution("pmaxtp")
    first = _spread(list(lines.attribution), len(rows))
    terms = _spread(list(lines.terms_notice), len(rows))
    for index, (table, duration) in enumerate(rows):
        row = document["data"][table].get(duration, {})
        writer.writerow(
            [
                document["method"],
                f"{document['latitude']:.4f}",
                f"{document['longitude']:.4f}",
                table,
                duration,
                *(row.get(p, "") for p in probabilities),
                document["edition"],
                document["fetched_at"],
                first[index],
                terms[index],
            ]
        )
    return out.getvalue()


@_route
@_needs_pmaxtp
async def pmaxtp_file(request: Request) -> Response:
    """PMAXTP of a point as a file packed by the server: CSV or JSON with PMAXTP's lines."""
    query = request.query_params
    params.only(query, ("latitude", "longitude", "method", "format"))
    fmt = params.choice(query.get("format"), "format", ("csv", "json"), "csv")
    method, latitude, longitude = _pmaxtp_query(query)
    document = await _pmaxtp_document(request, method, latitude, longitude)
    name = pmaxtp_file_name(method, latitude, longitude, fmt)
    if fmt == "json":
        body = dumps(
            {
                "schema": "obserwator-pmaxtp-export/1",
                **{
                    key: document[key]
                    for key in (
                        "method",
                        "latitude",
                        "longitude",
                        "durations",
                        "probabilities",
                        "data",
                        "edition",
                        "fetched_at",
                        "source",
                        "source_url",
                    )
                },
                "units": {
                    "ks": "mm",
                    "sg": "mm",
                    "rb": "mm",
                    "duration": "min",
                    "probability": "%",
                },
                **attribution("pmaxtp").fields(),
            },
            indent=2,
        )
    else:
        body = pmaxtp_csv(document).encode("utf-8")
    _gui(request).traffic.count("downloads")
    return attachment(request, body, filename=name, media_type=SEXT[fmt])


# --- files and command lines -------------------------------------------------------------


def _shown_command(command: str, options: Mapping[str, Any]) -> str:
    """
    The command line that makes the same file on the reader's computer.

    It is `format_command`'s canonical line without the server's root (the reader's
    default root stands for it) and with the bare file name as the output (in the
    reader's working directory): no server path (ADR-013 D4).
    """
    words = iter(shlex.split(obserwator.format_command(command, options=options)))
    shown: list[str] = []
    for word in words:
        if word == "--root":
            next(words, None)
        elif word == "--output":
            shown += [word, Path(next(words, "")).name]
        else:
            shown.append(word)
    return shlex.join(shown)


@_route
async def downloads(request: Request) -> Response:
    """The files of a station: its series and stored analyses in each format, with commands."""
    params.only(request.query_params, ())
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    files = []
    served_w = await _thread(
        lambda: {
            entry["dataset"]: _served_w(snapshot, entry["dataset"])
            for entry in snapshot.datasets_of(code)
        }
    )
    for entry in snapshot.datasets_of(code):
        dataset = entry["dataset"]
        descriptor = get_dataset(dataset)
        formats = {}
        for fmt in SERIES_FORMATS:
            name = series_file_name(dataset, code, fmt)
            options = {"dataset": dataset, "station": code, "output": name}
            formats[fmt] = {
                "file": name,
                "url": f"api/files/series/{dataset}/{code}?format={fmt}",
                "command": _shown_command(
                    "series export",
                    options if fmt == "csv" else {**options, "format": fmt},
                ),
            }
        files.append(
            {
                "dataset": dataset,
                "version": entry["version"],
                "formats": formats,
                "licence": {
                    "provider": get_provider(descriptor.provider).short_name,
                    "id": descriptor.license.id,
                    "url": descriptor.license.url,
                    "terms_url": descriptor.license.terms_url,
                },
                **(attribution(*dataset_origins(dataset)) | served_w[dataset]).fields(),
            }
        )
    stored = await _thread(lambda: state.analyses.list(code))
    analyses = None
    if stored:
        formats = {}
        for fmt in ANALYSES_FORMATS:
            name = analyses_file_name(code, None, fmt)
            formats[fmt] = {
                "file": name,
                "url": f"api/files/analyses/{code}?format={fmt}",
                "command": _shown_command(
                    "analyses export",
                    {"station": code, "format": fmt, "output": name},
                ),
            }
        analyses = {
            "version": stored[0].get("analyses_version"),
            "hydrolog": stored[0].get("hydrolog"),
            "computed_at": stored[0].get("computed_at"),
            "count": len(stored),
            "formats": formats,
            # The name of each analysis's own files (JSON, CSV), which the page offers.
            "each": {
                item["analysis"]: {
                    fmt: analyses_file_name(code, item["analysis"], fmt)
                    for fmt in ANALYSES_FORMATS
                }
                for item in stored
            },
            "attribution": stored[0].get("attribution", []),
            "terms_notice": stored[0].get("terms_notice", []),
        }
    return json_response(
        request,
        {"station": code, "series": files, "analyses": analyses},
        etag=_etag(
            request,
            "downloads",
            snapshot.key,
            code,
            None if analyses is None else analyses["version"],
        ),
    )


@_route
async def series_file(request: Request) -> Response:
    """A station's series as a file, made by `export_series` exactly as the CLI makes it."""
    query = request.query_params
    params.only(query, ("format",))
    snapshot = await _thread(lambda: _snapshot(request))
    dataset = _dataset(request, snapshot)
    code = _held(request, snapshot, dataset)
    fmt = params.choice(query.get("format"), "format", SERIES_FORMATS, "csv")
    state = _gui(request)
    name = series_file_name(dataset, code, fmt)
    etag = _etag(request, "file", snapshot.series[dataset].version.sha256, code, fmt)
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged
    root = state.config.root

    def export() -> bytes:
        if fmt != "parquet":
            lines = obserwator.export_series(
                root=root,
                dataset=dataset,
                station=code,
                format="json" if fmt == "json" else "csv",
            )
            return "".join(lines).encode("utf-8")
        # Parquet is binary and needs a file: a private one, removed at once.
        folder = Path(tempfile.mkdtemp(prefix="obserwator-gui-file-"))
        try:
            obserwator.export_series(
                root=root,
                dataset=dataset,
                station=code,
                format="parquet",
                output=folder / name,
            )
            return (folder / name).read_bytes()
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    body = await _thread(export)
    state.traffic.count("downloads")
    response = attachment(request, body, filename=name, media_type=SEXT[fmt], etag=etag)
    return _used(request, response, "files", dataset)


def _stations_query(
    query: Mapping[str, str],
) -> tuple[str | None, Kind | None]:
    """The provider and the kind of a stations file; None for every one."""
    provider = query.get("provider") or None
    if provider is not None:
        params.choice(provider, "provider", tuple(item.id for item in providers()))
    chosen = query.get("kind") or None
    if chosen is None:
        return provider, None
    params.choice(chosen, "kind", KINDS)
    return provider, next(kind for kind in KINDS if kind == chosen)


def _stations_of(
    snapshot: Snapshot, provider: str | None, kind: str | None
) -> list[StationFeature]:
    """The stations of the current catalogs of a provider and a kind; else ``not_found``."""
    chosen = [
        feature
        for feature in snapshot.features.values()
        if (provider is None or feature.provider == provider)
        and (kind is None or feature.properties.get("kind") == kind)
    ]
    if not chosen:
        raise GuiError(
            "not_found",
            message("gui.errors.no_stations"),
            details={"provider": provider, "kind": kind},
        )
    return chosen


@_route
async def stations_downloads(request: Request) -> Response:
    """
    The stations of the current catalogs as files: each format, its command line.

    Their lines are those of the stations chosen, PIG-PIB's W filled as its catalog's
    (`_catalog_w`), as the file `export_stations` makes carries them.
    """
    query = request.query_params
    params.only(query, ("provider", "kind"))
    provider, kind = _stations_query(query)
    snapshot = await _thread(lambda: _snapshot(request))
    chosen = _stations_of(snapshot, provider, kind)
    held = {feature.provider for feature in chosen}
    lines = Attribution()
    for feature in chosen:
        lines = lines | _station_origins(
            feature.provider, feature.properties, location=True, details=True
        )
    for found in await _thread(lambda: [_catalog_w(snapshot, p) for p in held]):
        lines = lines | found
    selection = {
        key: value for key, value in (("provider", provider), ("kind", kind)) if value
    }
    formats = {}
    for fmt in STATIONS_FORMATS:
        name = stations_file_name(provider, kind, fmt)
        options = {**selection, "output": name}
        formats[fmt] = {
            "file": name,
            "url": f"api/files/stations?{urlencode({'format': fmt, **selection})}",
            "command": _shown_command(
                "stations export",
                options if fmt == "geojson" else {**options, "format": fmt},
            ),
        }
    document = {
        "provider": provider,
        "kind": kind,
        "stations": len(chosen),
        "formats": formats,
        "licences": [
            {
                "provider": item.short_name,
                "id": item.license.id,
                "url": item.license.url,
                "terms_url": item.license.terms_url,
            }
            for item in providers()
            if item.id in held
        ],
        **lines.fields(),
    }
    return json_response(
        request,
        document,
        etag=_etag(request, "stations-downloads", snapshot.key, provider, kind),
    )


@_route
async def stations_file(request: Request) -> Response:
    """The stations of the current catalogs as a file, made by `export_stations`."""
    query = request.query_params
    params.only(query, ("format", "provider", "kind"))
    chosen = params.choice(query.get("format"), "format", STATIONS_FORMATS, "geojson")
    fmt: StationsFormat = "csv" if chosen == "csv" else "geojson"
    provider, kind = _stations_query(query)
    state = _gui(request)
    snapshot = await _thread(lambda: _snapshot(request))
    _stations_of(snapshot, provider, kind)
    etag = _etag(request, "stations-file", snapshot.key, fmt, provider, kind)
    unchanged = not_modified(request, etag)
    if unchanged is not None:
        return unchanged
    body = await _thread(lambda: state.root.stations_file(fmt, provider, kind))
    state.traffic.count("downloads")
    return attachment(
        request,
        body,
        filename=stations_file_name(provider, kind, fmt),
        media_type=SEXT[fmt],
        etag=etag,
    )


# --- the hand-off to Hydrolog -------------------------------------------------------------


@_route
async def handoff(request: Request) -> Response:
    """
    ``nogat-handoff/1`` around ``hydrolog-series/1`` (ADR-013 D12): a daily series or annual maxima.

    ``resolution=daily`` hands the days of the hydrological years chosen (a day without a
    value as null); ``resolution=annual`` hands the annual maxima that Hydrolog's result of
    the id ``analysis`` used (``annual_maxima`` and ``hydrological_years``), with the id's
    command, options and result in the envelope.
    """
    query = params.single(request.query_params)
    state = _gui(request)
    params.station(request.path_params["code"])
    variable = params.choice(query.pop("variable", None), "variable", ("Q", "H"), "Q")
    resolution = params.choice(
        query.pop("resolution", None), "resolution", ("daily", "annual"), "daily"
    )
    first = last = None
    analysis_id = f"flood_frequency.{variable}"
    overrides: dict[str, Any] = {}
    if resolution == "daily":
        first = params.year(query.pop("first_year", None), "first_year")
        last = params.year(query.pop("last_year", None), "last_year")
        params.years(first, last, first_option="first_year", last_option="last_year")
        params.only(query, ())
    else:
        analysis_id = query.pop("analysis", "") or analysis_id
        overrides = state.analyses.overrides(analysis_id, query)
    snapshot = await _thread(lambda: _snapshot(request))
    code = _station(request, snapshot)
    feature = snapshot.features[code]
    props = dict(feature.properties)
    name = str(props.get("name") or code)
    river = f" ({props['river']})" if props.get("river") else ""
    producer = {
        "tool": "obserwator",
        "version": state.version,
        "page": _page_address(request, code),
    }
    if resolution == "daily":
        dataset = next(
            (
                key
                for key in HYDRO_DAILY
                if key in snapshot.series and code in snapshot.series[key].stations
            ),
            None,
        )
        if dataset is None:
            raise GuiError(
                "not_found",
                message(
                    "gui.errors.no_series", station=code, dataset=", ".join(HYDRO_DAILY)
                ),
            )
        document, _ = await _thread(lambda: state.root.series_document(dataset, code))
        keep = [
            i
            for i, (year, value) in enumerate(
                zip(document["hydro_year"], document["values"][variable], strict=True)
            )
            if value is not None
            and (first is None or year >= first)
            and (last is None or year <= last)
        ]
        accumulated = {
            row for row, flag in document["flags"][variable] if flag == "accumulated"
        }
        keep = [i for i in keep if i not in accumulated]
        if not keep:
            raise GuiError(
                "not_found", message("gui.errors.no_values", variable=variable)
            )
        rows = range(keep[0], keep[-1] + 1)
        kept = set(keep)
        payload = {
            "schema": SERIES_SCHEMA,
            "name": f"{name} — {variable}",
            "variable": variable,
            "unit": document["units"][variable],
            "step": "day",
            "dates": [document["dates"][i] for i in rows],
            "values": [
                document["values"][variable][i] if i in kept else None for i in rows
            ],
        }
        lines = attribution(*dataset_origins(dataset))
        provenance = {
            "series": {
                "source": feature.provider.lower(),
                "provider": feature.provider,
                "station": code,
                "dataset": dataset,
                "series_version": snapshot.series[dataset].version.label,
            }
        }
        subject = message(
            "gui.handoff.subject_daily",
            lang=page_lang(request),
            station=f"{name}{river}",
            variable=variable,
        )
        result = None
    else:
        result_doc, _ = await state.analyses.get(
            snapshot, code, analysis_id, overrides, client=client_of(request)
        )
        found = (result_doc.get("envelope") or {}).get("result") or {}
        years, maxima = found.get("hydrological_years"), found.get("annual_maxima")
        if (
            result_doc.get("status") != "ok"
            or not isinstance(years, list)
            or not isinstance(maxima, list)
        ):
            raise GuiError(
                "not_found", message("gui.errors.no_values", variable=variable)
            )
        payload = {
            "schema": SERIES_SCHEMA,
            "name": f"{name} — {variable}",
            "variable": variable,
            "unit": get_dataset(result_doc["inputs"][0]["dataset"]).variables.get(
                variable
            )
            or get_dataset(result_doc["inputs"][0]["dataset"]).variables.get(
                f"{variable}_max"
            ),
            "step": "year",
            "statistic": "max",
            "year_type": "hydrological",
            "years": years,
            "values": maxima,
        }
        lines = Attribution(
            tuple(result_doc.get("attribution") or ()),
            tuple(result_doc.get("terms_notice") or ()),
        )
        provenance = {
            "series": {
                "source": feature.provider.lower(),
                "provider": feature.provider,
                "station": code,
                "dataset": result_doc["inputs"][0]["dataset"],
                "series_version": result_doc["inputs"][0]["series_version"],
                "command": f"hydrolog {result_doc['command']}",
                "options": result_doc["options"],
            }
        }
        subject = message(
            "gui.handoff.subject_annual",
            lang=page_lang(request),
            station=f"{name}{river}",
            variable=variable,
        )
        result = {
            "analysis": analysis_id,
            "hydrolog": result_doc["hydrolog"],
            "result": found,
        }
    document = {
        "schema": HANDOFF_SCHEMA,
        "created_at": utc_now(),
        "producer": producer,
        "subject": str(subject),
        **lines.fields(),
        "provenance": provenance,
        "payload": payload,
    }
    if result is not None:
        document["result"] = result
    response = json_response(request, clean(document))
    if result is None:
        return _used(request, response, "series", provenance["series"]["dataset"])
    return _used(request, response, "analyses", station_analyses_key(code))


def _page_address(request: Request, code: str) -> str:
    """The station's page: the deployment's address, else this app's, under its prefix."""
    base = _gui(request).config.gui.get("obserwator") or (
        f"{request.url.scheme}://{request.url.netloc}{request.scope.get('root_path', '')}"
    )
    return f"{base.rstrip('/')}/?station={code}"


# --- pages ------------------------------------------------------------------------------


@_route
async def terms_html(request: Request) -> Response:
    """``terms.html`` (DEV-15.7): the kit's terms, or the operator's, filled."""
    terms = _gui(request).terms
    if terms is None:
        raise GuiError("not_found", message("gui.errors.not_found", path="terms.html"))
    return Response(
        terms,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


def _moved(request: Request, location: str) -> Response:
    """``308`` to ``location``, relative to the request's path, with the request's query."""
    query = request.url.query
    return Response(
        status_code=308,
        headers={"Location": f"{location}?{query}" if query else location},
    )


async def terms_moved(request: Request) -> Response:
    """
    ``regulamin.html``, the regulamin's former path: ``308`` to ``terms.html`` for good.

    Every former path of a page or file answers so (ADR-042, Nogat DEV-2.6, ECO-101): its
    ``Location`` is relative, so the prefix the app is mounted under stays, and the
    browser keeps the address's fragment (RFC 9110 §10.2.2).
    """
    return _moved(request, "terms.html")


async def guide_moved(request: Request) -> Response:
    """
    ``instrukcja``, the guide's former folder, and every path under it: ``308`` to it.

    The same path under ``guide/``, for good (ADR-042), as `terms_moved`. A file renamed
    with the guide (``instrukcja.css``, its pictures) is not followed: the page fetches
    its own files, and nobody links them.
    """
    rest = request.path_params.get("rest")
    if rest is None:
        return _moved(request, "guide/")
    up = "../" * (1 + rest.count("/"))
    return _moved(request, f"{up}guide/{quote(rest)}")


@_route
async def border(request: Request) -> Response:
    """A packaged border of the offline map (ADR-013 D8)."""
    params.only(request.query_params, ())
    path = BORDERS.get(request.path_params["name"])
    if path is None:
        raise GuiError(
            "not_found",
            message("gui.errors.not_found", path=request.path_params["name"]),
        )
    return Response(
        path.read_bytes(),
        media_type="application/geo+json",
        headers={"Cache-Control": "no-cache"},
    )


async def touch_icon(request: Request) -> Response:
    """``apple-touch-icon-precomposed.png``: the same icon as ``apple-touch-icon.png``."""
    return FileResponse(WEB / "apple-touch-icon.png", media_type="image/png")


async def robots(request: Request) -> Response:
    """
    ``robots.txt``: crawlers may read the page but not the API, which computes on request.

    Made here rather than kept as a file of ``web/``: the API's path follows the prefix
    the app is mounted under.
    """
    prefix = request.scope.get("root_path", "").rstrip("/")
    return Response(
        f"User-agent: *\nDisallow: {prefix}/api/\n", media_type="text/plain"
    )


async def health(request: Request) -> Response:
    """
    ``health``: ``200`` with the state, the tool and its version, for an uptime monitor.

    Nogat DEV-15.21 (standard 1.11): it reads nothing of the data root and asks no
    provider, its query is ignored, its answer is never kept (``no-store``), and
    `Traffic` neither limits nor counts it (`obserwator.gui._traffic.HEALTH`); the access
    log records it as any request. Under a prefix it is ``<prefix>/health``.
    """
    return Response(
        dumps({"status": "ok", "app": environment.TOOL, "version": __version__}),
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


@_route
async def logo(request: Request) -> Response:
    """
    The operator's logo of ``[obserwator.instance]`` (ADR-025 D8), from the GUI's own origin.

    Its type was read from its content at the start (PNG, WebP or SVG); it carries
    `LOGO_CSP` and ``nosniff``, so an SVG opened by itself runs no script.
    """
    params.only(request.query_params, ())
    instance = _instance(request)
    found = None if instance is None else instance.logo
    if found is None:
        raise GuiError("not_found", message("gui.errors.not_found", path="api/logo"))
    etag = _etag(request, "logo", found.sha256)
    headers = {
        "Cache-Control": "no-cache",
        "ETag": f'"{etag}"',
        "Content-Security-Policy": LOGO_CSP,
        "X-Content-Type-Options": "nosniff",
    }
    if not_modified(request, etag) is not None:
        return Response(status_code=304, headers=headers)
    return Response(found.data, media_type=found.media_type, headers=headers)


@_route
async def area_outline(request: Request) -> Response:
    """The area of ``[obserwator.instance]`` (ADR-025 D5) as a GeoJSON Feature, for its outline."""
    params.only(request.query_params, ())
    instance = _instance(request)
    found = None if instance is None else instance.area
    if found is None:
        raise GuiError("not_found", message("gui.errors.not_found", path="api/area"))
    document = {
        "type": "Feature",
        "properties": {"mode": found.mode},
        "geometry": found.geometry,
    }
    return json_response(
        request, document, etag=_etag(request, "area", found.mode, found.sha256)
    )


@_route
async def api_not_found(request: Request) -> Response:
    """Any other address under ``api/``: 404 as the error document."""
    raise GuiError("not_found", message("gui.errors.not_found", path=request.url.path))


# --- headers ------------------------------------------------------------------------------


def csp(config: GuiConfig) -> str:
    """
    The page's Content-Security-Policy (ADR-013 D15): its own origin and its base maps' only.

    ``img-src`` and ``connect-src`` name the origins of the base maps the deployment
    allows, a copy's in its entry's place (Nogat DEV-15.15, ADR-040), and no other
    remote origin and no scheme source: none without a base map.
    """
    remote = "".join(f" {origin}" for origin in config.basemaps.origins)
    return "; ".join(
        [
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self'",
            "worker-src 'self'",
            f"img-src 'self' data: blob:{remote}",
            f"connect-src 'self'{remote}",
            "font-src 'self'",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


ADMIN_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self'",
        "connect-src 'self'",
        "font-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
"""The admin panel's Content-Security-Policy (DEV-15.13): its own origin alone."""
_REPORT_PATH = re.compile(r"/api/admin/feedback/[^/]+")
_TABLE_PATH = re.compile(r"/api/files/table/[^/]+")


def methods(path: str) -> tuple[str, ...]:
    """
    The methods a path takes, relative to the mount.

    Parameters
    ----------
    path : str
        The path without the mount's prefix.

    Returns
    -------
    tuple of str
        ``POST`` for ``api/feedback`` and a table's file (``api/files/table/{code}``),
        ``PATCH`` and ``DELETE`` for a report of the admin panel
        (``api/admin/feedback/{id}``), ``GET`` and ``HEAD`` for the rest.
    """
    if path == "/api/feedback" or _TABLE_PATH.fullmatch(path):
        return ("POST",)
    if _REPORT_PATH.fullmatch(path):
        return ("PATCH", "DELETE")
    return ("GET", "HEAD")


def _security(policy: str) -> list[tuple[bytes, bytes]]:
    """The headers of ADR-013 D15 with a Content-Security-Policy and those of both servers."""
    return [
        (b"content-security-policy", policy.encode()),
        (b"x-frame-options", b"DENY"),
        *security_headers(),
        (b"cross-origin-opener-policy", b"same-origin"),
        (b"cross-origin-resource-policy", b"same-origin"),
    ]


def host_name(host: str) -> str:
    """The name of a ``Host`` header or an address's host: lower case, without the port."""
    try:
        return urlsplit(f"//{host.strip()}").hostname or ""
    except ValueError:
        return ""


def served_hosts(config: GuiConfig) -> frozenset[str]:
    """
    The names the GUI answers to (`GuiConfig.allowed_hosts`).

    ``localhost``, the hosts of the deployment's GUIs (``[nogat.gui]``, the GUI's own
    among them) and those of ``allowed_hosts``. An IP address needs no name here
    (`_answers`).
    """
    addresses = (urlsplit(address).netloc for address in config.gui.values())
    names = {host_name(host) for host in (*addresses, *config.allowed_hosts)}
    return frozenset({"localhost", *names} - {""})


def _answers(host: str, names: frozenset[str]) -> bool:
    """
    Whether a request's ``Host`` is one the GUI answers to: an IP address or a name.

    A page of another site reaches this computer only by a name of its own that it
    points here, never by an address, which would be another origin to the browser.
    """
    name = host_name(host)
    if name in names:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


class SecurityHeaders:
    """
    The names, the methods of each path (`methods`) and the headers of ADR-013 D15.

    A request whose ``Host`` is none of the GUI's names (`served_hosts`) is ``403``
    ``forbidden`` (``details.reason`` ``invalid_host``) but at ``health``.

    An answer of the admin panel (`is_admin`, Nogat DEV-15.13) carries `ADMIN_CSP`
    and ``Cache-Control: no-store`` whatever its route set; any other answer the
    page's policy and ``Cache-Control: no-cache`` unless its route set another.
    """

    def __init__(self, app: ASGIApp, *, policy: str, hosts: frozenset[str]) -> None:
        self.app = app
        self.hosts = hosts
        self.headers = _security(policy)
        self.admin_headers = _security(ADMIN_CSP)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = (
            scope["path"][len(scope.get("root_path", "")) :]
            if scope["path"].startswith(scope.get("root_path", ""))
            else scope["path"]
        )
        allowed = methods(path)
        admin = is_admin(path)
        headers = self.admin_headers if admin else self.headers

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                given = list(message.get("headers", []))
                if admin:
                    given = [
                        pair for pair in given if pair[0].lower() != b"cache-control"
                    ]
                names = {name.lower() for name, _ in given}
                given += [pair for pair in headers if pair[0] not in names]
                if b"cache-control" not in names:
                    given.append(
                        (b"cache-control", b"no-store" if admin else b"no-cache")
                    )
                message["headers"] = given
            await send(message)

        host = Headers(scope=scope).get("host", "")
        if path != HEALTH and not _answers(host, self.hosts):
            refused = GuiError(
                "forbidden",
                message("gui.errors.invalid_host", host=host[: params.MAX_TEXT]),
                details={"reason": "invalid_host"},
            )
            await error_response(Request(scope), refused)(scope, receive, wrapped)
            return
        if scope["method"] not in allowed:
            request = Request(scope, receive)
            lang = page_lang(request)
            exc = GuiError(
                "method_not_allowed",
                message(
                    "gui.errors.method_not_allowed",
                    method=scope["method"],
                    allowed=", ".join(allowed),
                ),
                headers={"Allow": ", ".join(allowed)},
            )
            body = dumps(error_body(exc, lang))
            response = Response(
                body,
                status_code=405,
                media_type="application/json",
                headers={"Allow": ", ".join(allowed), "Content-Language": lang},
            )
            await response(scope, receive, wrapped)
            return
        await self.app(scope, receive, wrapped)


# --- the app --------------------------------------------------------------------------------


def build_app(
    config: GuiConfig,
    *,
    state: GuiState | None = None,
    log: ServerLog | None = None,
) -> Starlette:
    """
    The app for resolved settings: routes, static files, middleware and lifespan.

    When the GUI's own directory and the data root overlap
    (`GuiConfig.writes_own_files`), the app writes none of its files (ADR-013 D16): no
    statistics, „Zgłoś uwagę” off, the records of use in memory only; one warning says
    so. Otherwise the records of use (Copernicus Marine's licence 2.6, ADR-047) go to
    ``use-records.jsonl`` in its directory (`obserwator.use_records`), every five
    minutes and at shutdown. A deprecated base-map setting
    the settings translated (``gui_basemap_url``, ``gui_basemap_attribution``; ADR-040)
    is one warning each, naming ``basemaps`` and ``basemap_mirrors``.

    The static files take their type from `mimetypes`, which on Windows reads the
    registry (``application/javascript`` for a script, or ``text/plain`` after some
    installers), so ``.js`` and ``.mjs`` are registered there as ``text/javascript``
    (RFC 9239), the type of the page's scripts on every system.

    Parameters
    ----------
    config : GuiConfig
        The settings.
    state : GuiState or None, optional
        Prepared parts (tests give recorded live sources); built from ``config`` by default.
    log : ServerLog or None, optional
        Where the access log goes (Nogat DEV-12.4 to DEV-12.9): with it the outermost
        middleware is `AccessLog`, outside the rate limit, one record per request but
        the static content of `QUIET` answered below 400. None (default) logs no
        request, as a host with its own access log mounts the app; ``obserwator gui
        serve`` gives one.

    Returns
    -------
    Starlette
        The app.
    """
    if state is None:
        # A weak admin key: a warning here, an error at the start of an instance
        # (`GuiConfig.resolve`, ADR-025)
        check_credentials(
            "admin", strict=config.instance is not None and config.instance.declared
        )
        for _, notice in config.basemaps.notices:
            LOG.warning("%s", notice)
        if config.operator is not None and served_hosts(config) == {"localhost"}:
            LOG.warning("%s", message("gui.server.no_name"))
        writes = config.writes_own_files
        if not writes:
            LOG.warning(
                "%s",
                message(
                    "gui.server.gui_dir_in_root",
                    gui_dir=str(config.gui_dir),
                    root=str(config.root),
                ),
            )
        state = GuiState(
            config=config,
            root=DataRoot(config.root, scope=config.instance),
            analyses=Analyses(config.root, queue=config.analyses_queue),
            current=CurrentData(log=log),
            pmaxtp=Pmaxtp(
                log=log,
                limit=config.pmaxtp_limit,
                total=config.pmaxtp_total_limit,
                window=config.request_window,
            ),
            tail=LiveTail(log=log),
            traffic=TrafficState(
                limit=config.request_limit,
                window=config.request_window,
                directory=config.gui_dir,
                writes=writes,
            ),
            feedback=Feedback(
                config.gui_dir / "feedback.jsonl",
                writes=writes,
                daily=config.feedback_daily_limit,
                max_bytes=config.feedback_max_mb * 1024 * 1024,
            ),
            terms=terms_page(config, WEB),
            use_records=UseRecords(
                config.gui_dir / USE_RECORDS_FILE if writes else None
            ),
        )

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        await state.traffic.start()
        await state.use_records.start()
        try:
            yield
        finally:
            await state.use_records.stop()
            await state.traffic.stop()

    for suffix in (".js", ".mjs"):
        mimetypes.add_type("text/javascript", suffix)
    # Obserwator's own address in [nogat.gui], as the regulamin's service_url reads it,
    # fills the start page's og:url and og:image (Nogat DEV-15.18)
    site = Site.load(WEB, address=config.gui.get("obserwator"))

    routes = [
        Route("/api/session", session),
        Route("/api/texts", texts),
        Route("/api/stations", stations),
        Route("/api/stations/{code}", station),
        Route("/api/series/{dataset}/{code}", series),
        Route("/api/analyses/{code}", analyses),
        Route("/api/analysis/{code}/{analysis}", analysis),
        Route("/api/current", current),
        Route("/api/current/{code}", current_station),
        Route("/api/station/{code}/subdaily", subdaily),
        Route("/api/pmaxtp", pmaxtp),
        Route("/api/downloads/stations", stations_downloads),
        Route("/api/downloads/{code}", downloads),
        Route("/api/files/stations", stations_file),
        Route("/api/files/series/{dataset}/{code}", series_file),
        Route("/api/files/analysis/{code}/{analysis}", analysis_file),
        Route("/api/files/analyses/{code}", analyses_file),
        Route("/api/files/table/{code}", table_file, methods=["POST"]),
        Route("/api/catchments/{code}", catchment),
        Route("/api/files/catchment/{code}", catchment_file_route),
        Route("/api/files/pmaxtp", pmaxtp_file),
        Route("/api/handoff/{code}", handoff),
        Route("/api/prototype/stripes/{code}", _route(stripes_prototype)),
        Route("/api/feedback", post_feedback, methods=["POST"]),
        Route("/api/admin/feedback", admin_feedback),
        Route("/api/admin/feedback/{id}", admin_report, methods=["PATCH", "DELETE"]),
        Route("/api/admin/stats", admin_stats),
        Route("/api/admin/status", admin_status),
        Route("/api/admin", admin_not_found),
        Route("/api/admin/{rest:path}", admin_not_found),
        Route("/api/logo", logo),
        Route("/api/area", area_outline),
        Route("/api/{rest:path}", api_not_found),
        Route("/admin", admin_page),
        Route("/terms.html", terms_html),
        Route("/regulamin.html", terms_moved),
        Route("/instrukcja", guide_moved),
        Route("/instrukcja/{rest:path}", guide_moved),
        Route("/data/{name}", border),
        Route("/apple-touch-icon-precomposed.png", touch_icon),
        Route("/robots.txt", robots),
        Route("/health", health),
        Route("/", site.index),
        Route("/index.html", site.index),
        Mount("/", WebFiles(site=site, directory=WEB, html=True)),
    ]
    middleware = [
        Middleware(Traffic, state=state.traffic),
        Middleware(SecurityHeaders, policy=csp(config), hosts=served_hosts(config)),
        Middleware(GZipMiddleware, minimum_size=1024),
    ]
    if log is not None:
        middleware.insert(0, Middleware(AccessLog, log=log, quiet=QUIET))
    app = Starlette(routes=routes, middleware=middleware, lifespan=lifespan)
    app.state.gui = state
    return app
