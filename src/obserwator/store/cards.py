"""
What a page shows of a station, each as one document: card, recent hours, hand-off (ADR-065).

The GUI's private routes and the commands ``stations read``, ``series subdaily`` and
``series handoff`` give the same documents, made here from a `obserwator.store.snapshot.Snapshot`: a server gives
the one it keeps, a command on the reader's own computer reads that station's part of the
root (`read_station`, `read_subdaily`, `make_handoff`). Every document carries the lines of what it shows
(ADR-012), PIG-PIB's W and CAMELS-PL's L filled as the versions read name them.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any, Literal, cast

from obserwator import _environment as environment
from obserwator._jsonable import iso_utc, utc_now
from obserwator._version import __version__
from obserwator.attribution import (
    Attribution,
    attribution,
    border_origin,
    dataset_origin,
    dataset_origins,
    fillable,
    filled,
    provider_origin,
)
from obserwator.captures import publication, switched_off
from obserwator.datasets import (
    _CATALOG_DATASETS,
    datasets,
    get_dataset,
    get_provider,
    monthly_series,
)
from obserwator.exceptions import ObserwatorError, ObserwatorValidationError
from obserwator.messages import message
from obserwator.providers.pl.imgw import CAMELS_RELEASE
from obserwator.store.analyses import (
    _data_root,
    analysis_document,
    compute_analysis,
    stored_analysis,
)
from obserwator.store.catalog import RootArg
from obserwator.store.catalog import _catalog_lines as _catalog_attribution
from obserwator.store.live_tail import LiveTail, Tail, utc_hour
from obserwator.store.reader import read_meta
from obserwator.store.series import _version_lines
from obserwator.store.snapshot import (
    Held,
    Snapshot,
    read_snapshot,
    record_years,
    series_document,
    slice_document,
)
from obserwator.store.types import Cancel, StationFeature

__all__ = ["make_handoff", "read_station", "read_subdaily"]

CARD_SCHEMA = "obserwator-station-card/1"
HANDOFF_SCHEMA = "nogat-handoff/1"
SERIES_SCHEMA = "hydrolog-series/1"
SUBDAILY_SCHEMA = "obserwator-subdaily/1"
HYDRO_DAILY = ("pl.imgw.hydro_daily", "cz.chmu.hydro_daily")
"""The daily hydrological series a hand-off takes, the first that holds the station."""
HANDOFF_VARIABLES = ("Q", "H")
RESOLUTIONS = ("daily", "annual")
Variable = Literal["Q", "H"]
Resolution = Literal["daily", "annual"]


def _absent(text: str, **details: object) -> ObserwatorError:
    return ObserwatorError(text, code="not_found", details=details)


def known_station(snapshot: Snapshot, code: str) -> StationFeature:
    """A station of the current catalogs; ``not_found`` (``details.option``) for no such."""
    found = snapshot.features.get(code)
    if found is None:
        raise _absent(
            message("gui.errors.no_station", station=code), option="station", value=code
        )
    return found


# --- the lines ----------------------------------------------------------------------------


def station_origins(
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


def served_lines(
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


def catalog_lines(snapshot: Snapshot, provider: str) -> Attribution:
    """
    The filled W or L of a provider's current catalog: PIG-PIB's, CAMELS-PL's.

    Of IMGW-PIB's the L of the release that placed some of its gauges (ADR-081).

    PIG-PIB's W names the years and days of the station sources its catalog was built
    from (ADR-035), CAMELS-PL's L the release (ADR-036), as the catalog's sidecar
    records them (``extra.catalog``) and as ``stations find`` and the stations file
    fill them; it joins the provider's lines, where the filled line takes the place of
    the table's. Every other provider gives none. Reads the sidecar once per version
    (`_held_catalog_lines`): call it in a worker thread.
    """
    version = snapshot.catalogs.get(provider)
    owner = get_provider(provider)
    if version is None or not (
        fillable(owner.license.attribution) or owner.adapter.located_by
    ):
        return Attribution()
    return _held_catalog_lines(provider, version.path)


@functools.lru_cache(maxsize=16)
def _held_catalog_lines(provider: str, path: Path) -> Attribution:
    """The filled W or L of a catalog version (`catalog_lines`), read once: none ever changes."""
    sources = cast("list[dict[str, Any]]", read_meta(path).extra.get("catalog") or ())
    lines = _catalog_attribution(get_provider(provider), {}, sources=sources)
    return Attribution(filled(lines.attribution))


def joined_lines(snapshot: Snapshot, code: str) -> dict[str, Attribution]:
    """
    The lines of each catalog joined to a station (ADR-036), by its provider in lower case.

    A provider whose catalog joins another's stations (`ProviderAdapter.joins`:
    CAMELS-PL's attributes, ``camels``) adds its groups to the station's properties
    (`read_snapshot`); their lines are those of its current catalog's data (CAMELS-PL's and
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
    """The lines of a joined catalog's version (`joined_lines`), read once."""
    descriptor = get_provider(provider)
    own = descriptor.adapter.dataset_origins(_CATALOG_DATASETS[provider])
    lines = attribution(*(own or (provider_origin(provider),)))
    return lines | _held_catalog_lines(provider, path)


def hourly_chart(
    feature: StationFeature, *, every: bool = False
) -> tuple[str, str | None]:
    """
    The hourly series and the live tail's dataset of a station's chart in „teraz” (ADR-030's step O6).

    Returns
    -------
    tuple of (str, str or None)
        The provider's hourly hydrological series (ADR-031) and the capture dataset of
        its adapter's live tail (`ProviderAdapter.live_source`; None without one, or
        while it is ``off``, ADR-079).

    Raises
    ------
    ObserwatorError
        ``not_found`` before any request: of a station of another kind than
        hydrological (``details.reason`` ``kind``; a groundwater object has no current
        chart, ADR-032), of a provider without an hourly series (``provider``), and of
        one whose series or live tail comes from a source set ``private`` (``private``:
        ADR-030 D5, the state in force read on every request), unless ``every``
        source is read, on the reader's own computer.
    """
    if feature.properties.get("kind") != "hydro":
        raise _absent(message("gui.errors.no_chart_kind"), reason="kind")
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
        raise _absent(
            message("gui.errors.no_chart_provider", provider=provider.short_name),
            reason="provider",
        )
    live = provider.adapter.live_source
    if live is not None and switched_off(live):
        live = None
    if not every and any(
        publication(key) == "private" for key in (dataset, live) if key is not None
    ):
        raise _absent(
            message("gui.errors.chart_private", station=feature.station_code),
            reason="private",
        )
    return dataset, live


def serves_chart(feature: StationFeature, *, every: bool = False) -> bool:
    """Whether a station has the chart of „teraz” (`hourly_chart`)."""
    try:
        hourly_chart(feature, every=every)
    except ObserwatorError:
        return False
    return True


# --- the hours of the chart ---------------------------------------------------------------


@dataclass(frozen=True)
class StoredHours:
    """
    A station's stored hours of its chart in „teraz” (`subdaily_stored`), before the live tail.

    Attributes
    ----------
    code, provider : str
        The station and its provider.
    dataset : str
        The hourly series read.
    live : str or None
        The dataset of the live tail; None for a provider without one.
    start : date or None
        The first UTC day asked; None for every stored hour.
    since : datetime or None
        The newest stored hour of any variable; None without one.
    hours : Mapping of str to object
        ``dates``, ``values``, ``flags``, ``tiers`` and ``versions`` of the hours.
    """

    code: str
    provider: str
    dataset: str
    live: str | None
    start: date | None
    since: datetime | None
    hours: Mapping[str, Any]

    def wants(self, now: datetime) -> bool:
        """Whether the provider is asked for later hours: the newest is before this one."""
        return self.live is not None and (
            self.since is None or self.since < utc_hour(now)
        )


def _newest_hour(held: Held | None) -> datetime | None:
    """The newest stored hour of any variable of a station's hourly series (UTC)."""
    lasts = [] if held is None else [c.last for c in held.variables.values() if c.last]
    return datetime.fromisoformat(max(lasts)) if lasts else None


def subdaily_stored(
    snapshot: Snapshot,
    code: str,
    start: date | None,
    *,
    read: Callable[[str, str | None], Mapping[str, Any]],
) -> StoredHours:
    """
    The stored hours of a station's chart, from the months of the range only.

    Parameters
    ----------
    snapshot : Snapshot
        The current versions.
    code : str
        The station.
    start : date or None
        The first UTC day; None for every stored hour.
    read : callable
        ``read(dataset, month)``: the station's series document from ``month``
        (``YYYY-MM``, None from the first) on.

    Raises
    ------
    ObserwatorError
        ``not_found`` for a station the catalogs do not hold or without the chart
        (`hourly_chart`).
    """
    feature = known_station(snapshot, code)
    dataset, live = hourly_chart(feature, every=snapshot.every)
    names = tuple(get_dataset(dataset).variables)
    series = snapshot.series.get(dataset)
    held = None if series is None else series.stations.get(code)
    hours: dict[str, Any] = {
        "dates": [],
        "values": {name: [] for name in names},
        "flags": {name: [] for name in names},
        "tiers": {name: [] for name in names},
        "versions": [],
    }
    if held is not None:
        month = None if start is None else f"{start:%Y-%m}"
        part = slice_document(read(dataset, month), None, start, None)
        hours = {key: part[key] for key in hours}
    return StoredHours(
        code, feature.provider, dataset, live, start, _newest_hour(held), hours
    )


def subdaily_document(
    snapshot: Snapshot, chart: StoredHours, tail: Tail | None
) -> dict[str, Any]:
    """
    A station's hours of its chart in „teraz” as one document (ADR-030's step O6, ADR-065).

    ``stored``: the hours of the data root's hourly series (ADR-031), each variable's
    tiers as runs ``[first_row, last_row, tier]``, the months' versions and ``last``, the
    newest stored hour. ``live``: the hours after it that the provider gives now, with
    their tier, when they came and the error of a failed request (a catalog message);
    null when nothing was asked. The lines are those of the tiers served and of the live
    tail.
    """
    descriptor = get_dataset(chart.dataset)
    since, start = chart.since, chart.start
    stored = {**chart.hours, "last": None if since is None else iso_utc(since)}
    tiers = {get_dataset(key).tier: key for key in descriptor.inputs or ()}
    shown = {tier for runs in stored["tiers"].values() for _, _, tier in runs}
    found = [dataset_origin(tiers[tier]) for tier in shown if tier in tiers]
    recent: dict[str, Any] | None = None
    if tail is not None and chart.live is not None:
        first = None if start is None else datetime.combine(start, time.min, tzinfo=UTC)
        times, values = tail.hours_after(since, first)
        recent = {
            "dataset": chart.live,
            "tier": get_dataset(chart.live).tier,
            "dates": [iso_utc(moment) for moment in times],
            "values": {
                name: values.get(name, [None] * len(times))
                for name in descriptor.variables
            },
            "hours": tail.hours,
            "fetched_at": tail.fetched_at,
            "error": None if tail.error is None else tail.error.detail,
        }
        if times:
            found.append(dataset_origin(chart.live))
    lines = attribution(*found)
    if shown:
        lines |= served_lines(snapshot, chart.dataset, labels=stored["versions"])
    return {
        "schema": SUBDAILY_SCHEMA,
        "station_code": chart.code,
        "station": chart.code,
        "provider": chart.provider,
        "dataset": chart.dataset,
        "from": None if start is None else start.isoformat(),
        "units": dict(descriptor.variables),
        "stored": stored,
        "live": recent,
        **lines.fields(),
    }


def read_subdaily(
    root: RootArg | None = None, /, *, station: str, start: date | None = None
) -> dict[str, Any]:
    """
    Read a hydrological station's hours: the stored ones and those its provider gives now.

    The hourly series of the data root (ADR-031), of a provider that has one, from the
    day ``start`` on, then, when its newest hour is older than the current one, the
    later hours, asked of the provider once (hydro-back or ČHMÚ's ``now`` file). Unlike
    `read_series`, which gives the stored series alone, a provider that fails leaves
    the stored hours and its error in ``live``. Nothing is written to the root; the
    answers go to the capture spool, as those of every current value (ADR-030).

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; the default one without it.
    station : str
        Station code.
    start : date or None, optional
        The first UTC day; every stored hour without it.

    Returns
    -------
    dict
        The document ``obserwator-subdaily/1`` (`subdaily_document`).

    Raises
    ------
    ObserwatorError
        ``not_found`` for a station the catalogs do not hold, of another kind than
        hydrological or of a provider without an hourly series (``details.reason``).
    ObserwatorStoreError
        Code ``store_unavailable`` when the root is no data root.
    """
    path = _data_root(root)
    snapshot = read_snapshot(path, station=station, every=True)
    chart = subdaily_stored(
        snapshot,
        station,
        start,
        read=lambda dataset, month: series_document(
            dataset, station, snapshot.series[dataset], since=month
        ),
    )
    tail = LiveTail()
    asked = (
        tail.get(chart.provider, station, chart.since)
        if chart.wants(tail.now())
        else None
    )
    return subdaily_document(snapshot, chart, asked)


# --- the card -----------------------------------------------------------------------------


def missing_parts(
    feature: StationFeature, *, every: bool = False
) -> list[dict[str, Any]]:
    """
    What a station's card has not, and why, each in a whole sentence (ADR-079 D5).

    ``location`` of a station without coordinates (``reason`` the catalog's
    ``location_missing_reason``), ``subdaily`` of a hydrological one whose chart of
    „teraz” is not served (`hourly_chart`'s ``details.reason``) and ``live`` of one whose
    chart ends with the stored hours, its live source being ``off``.
    """
    adapter = get_provider(feature.provider).adapter
    name = get_provider(feature.provider).short_name
    found: list[dict[str, Any]] = []

    def add(what: str, reason: object, text: str) -> None:
        found.append({"what": what, "reason": reason, "text": text})

    if feature.geometry is None:
        why = feature.properties.get("location_missing_reason")
        own = adapter.no_location(feature.properties) if why == "none" else None
        common = (
            message("stations.missing_location", provider=name)
            if why in ("none", None)
            else message("stations.missing_location_wrong", provider=name)
        )
        add("location", why, own or common)
    if feature.properties.get("kind") == "hydro":
        try:
            _, live = hourly_chart(feature, every=every)
        except ObserwatorError as exc:
            add("subdaily", exc.details["reason"], exc.detail)
        else:
            if live is None and adapter.live_source is not None:
                text = message("stations.missing_live_hours", provider=name)
                add("live", "off", text)
    return found


def station_card(snapshot: Snapshot, code: str) -> dict[str, Any]:
    """
    One station: its catalog properties, the series holding it and their lines.

    ``profiles`` names the profiles that hold a sea platform (ADR-047: each dataset with
    its version and, per variable, its depths, first and last hour with a record and
    values; `Snapshot.profiles_of`); the station's record (``first``, ``last``) spans its
    series and profiles. ``subdaily`` says whether the station has the chart of „teraz”
    (ADR-030's step O6, `hourly_chart`) and ``missing`` what the station has not and why
    (`missing_parts`). The lines of its catalog part fill PIG-PIB's W
    as its catalog's (`catalog_lines`), those of its series as their versions'
    (`served_lines`). A catalog joined to the station (CAMELS-PL's attributes,
    ``properties.camels``, ADR-036) adds its lines to the document's and as a part of
    their own, named by its provider in lower case (``attribution_parts.camels``,
    `joined_lines`). Reads sidecars, each once per version: a server calls it in a
    worker thread.

    Parameters
    ----------
    snapshot : Snapshot
        The data root's current versions.
    code : str
        The station.

    Returns
    -------
    dict
        ``obserwator-station-card/1``.

    Raises
    ------
    ObserwatorError
        ``not_found`` for a station the catalogs do not hold.
    """
    feature = known_station(snapshot, code)
    props = dict(feature.properties)
    held = snapshot.datasets_of(code)
    profiled = snapshot.profiles_of(code)
    lon, lat = feature.geometry if feature.geometry else (None, None)
    catalog = station_origins(feature.provider, props, location=True, details=True)
    if props.get("location_source") == CAMELS_RELEASE or fillable(
        get_provider(feature.provider).license.attribution
    ):
        catalog |= catalog_lines(snapshot, feature.provider)
    joined = joined_lines(snapshot, code)
    shown = catalog
    for lines in joined.values():
        shown = shown | lines
    # The analyses apply to the station's own series: a joined provider's series
    # (CAMELS-PL's, ADR-036) add their lines to the series' alone.
    series_lines = Attribution()
    results_lines = Attribution()
    for entry in held:
        lines = attribution(*dataset_origins(entry["dataset"])) | served_lines(
            snapshot, entry["dataset"]
        )
        series_lines = series_lines | lines
        if entry["provider"] == feature.provider:
            results_lines = results_lines | lines
    return {
        "schema": CARD_SCHEMA,
        "code": code,
        "provider": feature.provider,
        "lon": lon,
        "lat": lat,
        "properties": props,
        "datasets": held,
        "profiles": profiled,
        "subdaily": serves_chart(feature, every=snapshot.every),
        "missing": missing_parts(feature, every=snapshot.every),
        **record_years([*held, *profiled]),
        **shown.fields(),
        "attribution_parts": {
            "catalog": catalog.fields(),
            "series": series_lines.fields() if held else None,
            "results": results_lines.fields() if held else None,
            **{name: lines.fields() for name, lines in joined.items()},
        },
    }


def read_station(root: RootArg | None = None, /, *, station: str) -> dict[str, Any]:
    """
    Read the card of one station: its catalog entry, the series holding it, their lines.

    Reads the current catalogs, series and profiles of the station's provider, those of
    private sources (ADR-030 D5) and under the E-OBS data policy (ADR-036) included.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default root.
    station : str
        Station code.

    Returns
    -------
    dict
        ``obserwator-station-card/1``: ``code``, ``provider``, ``lon``, ``lat``, the
        catalog's ``properties``, ``datasets`` (each current series that holds the
        station: its version, years and the coverage of each variable), ``profiles``,
        ``subdaily`` (whether `series subdaily` serves it), the ``first`` and ``last``
        year with a value, ``attribution``, ``terms_notice`` and
        ``attribution_parts`` (the lines of the catalog, the series and the analyses).

    Raises
    ------
    ObserwatorError
        ``not_found`` for a station the current catalogs do not hold.
    ObserwatorStoreError
        When ``root`` is no data root.
    """
    path = _data_root(root)
    return station_card(read_snapshot(path, station=station, every=True), station)


# --- the hand-off to Hydrolog ----------------------------------------------------------------


def _handoff(
    feature: StationFeature,
    variable: str,
    subject: str,
    *,
    payload: Mapping[str, Any],
    origin: Mapping[str, Any],
    lines: Attribution,
    page: str | None,
    result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The envelope ``nogat-handoff/1`` around one ``hydrolog-series/1``."""
    name = _station_name(feature)
    river = feature.properties.get("river")
    return {
        "schema": HANDOFF_SCHEMA,
        "created_at": utc_now(),
        "producer": {
            "tool": environment.TOOL,
            "version": __version__,
            **({} if page is None else {"page": page}),
        },
        # A catalog message: written in the language of the caller
        "subject": message(
            subject, station=f"{name} ({river})" if river else name, variable=variable
        ),
        **lines.fields(),
        "provenance": {
            "series": {
                "source": feature.provider.lower(),
                "provider": feature.provider,
                "station_code": feature.station_code,
                "station": feature.station_code,
                **origin,
            }
        },
        "payload": {
            "schema": SERIES_SCHEMA,
            "name": f"{name} — {variable}",
            "variable": variable,
            **payload,
        },
        **({} if result is None else {"result": dict(result)}),
    }


def _station_name(feature: StationFeature) -> str:
    return str(feature.properties.get("name") or feature.station_code)


def daily_handoff(
    snapshot: Snapshot,
    code: str,
    read: Callable[[str], Mapping[str, Any]],
    *,
    variable: str,
    first_year: int | None = None,
    last_year: int | None = None,
    page: str | None = None,
) -> dict[str, Any]:
    """
    A station's daily series for Hydrolog: the days of the hydrological years chosen.

    Parameters
    ----------
    snapshot : Snapshot
        The data root's current versions.
    code : str
        The station.
    read : callable
        ``read(dataset)``: the station's series document (`series_document`).
    variable : {"Q", "H"}
        Flow or water level.
    first_year, last_year : int or None, optional
        The hydrological years; None from the first, to the last.
    page : str or None, optional
        The station's address in the GUI, ``producer.page``.

    Returns
    -------
    dict
        ``nogat-handoff/1``; a day without a value between the first and the last with
        one is null, and so is a value accumulated over several days.

    Raises
    ------
    ObserwatorError
        ``not_found`` for a station without a daily hydrological series, or without a
        value in the years chosen.
    """
    feature = known_station(snapshot, code)
    dataset = next(
        (
            key
            for key in HYDRO_DAILY
            if key in snapshot.series and code in snapshot.series[key].stations
        ),
        None,
    )
    if dataset is None:
        raise _absent(
            message(
                "gui.errors.no_series", station=code, dataset=", ".join(HYDRO_DAILY)
            )
        )
    document = read(dataset)
    values = document["values"][variable]
    accumulated = {
        row for row, flag in document["flags"][variable] if flag == "accumulated"
    }
    kept = {
        row
        for row, (year, value) in enumerate(
            zip(document["hydro_year"], values, strict=True)
        )
        if value is not None
        and row not in accumulated
        and (first_year is None or year >= first_year)
        and (last_year is None or year <= last_year)
    }
    if not kept:
        raise _absent(message("gui.errors.no_values", variable=variable))
    rows = range(min(kept), max(kept) + 1)
    return _handoff(
        feature,
        variable,
        "gui.handoff.subject_daily",
        payload={
            "unit": document["units"][variable],
            "step": "day",
            "dates": [document["dates"][row] for row in rows],
            "values": [values[row] if row in kept else None for row in rows],
        },
        origin={
            "dataset": dataset,
            "series_version": snapshot.series[dataset].version.label,
        },
        lines=attribution(*dataset_origins(dataset)),
        page=page,
    )


def annual_handoff(
    snapshot: Snapshot,
    code: str,
    found: Mapping[str, Any],
    *,
    variable: str,
    page: str | None = None,
) -> dict[str, Any]:
    """
    The annual maxima an analysis used, for Hydrolog, with the analysis' own result.

    Parameters
    ----------
    snapshot : Snapshot
        The data root's current versions.
    code : str
        The station.
    found : Mapping
        The analysis, stored or computed now (`analysis_document`), whose result has
        ``hydrological_years`` and ``annual_maxima`` (``flood_frequency.*``).
    variable : {"Q", "H"}
        Flow or water level.
    page : str or None, optional
        The station's address in the GUI, ``producer.page``.

    Returns
    -------
    dict
        ``nogat-handoff/1`` with the analysis' command and options in ``provenance``
        and its answer in ``result``.

    Raises
    ------
    ObserwatorError
        ``not_found`` when the analysis failed or its result names no annual maxima.
    """
    feature = known_station(snapshot, code)
    answer = (found.get("envelope") or {}).get("result") or {}
    years, maxima = answer.get("hydrological_years"), answer.get("annual_maxima")
    if (
        found.get("status") != "ok"
        or not isinstance(years, list)
        or not isinstance(maxima, list)
    ):
        raise _absent(message("gui.errors.no_values", variable=variable))
    source = found["inputs"][0]
    units = get_dataset(source["dataset"]).variables
    return _handoff(
        feature,
        variable,
        "gui.handoff.subject_annual",
        payload={
            "unit": units.get(variable) or units.get(f"{variable}_max"),
            "step": "year",
            "statistic": "max",
            "year_type": "hydrological",
            "years": years,
            "values": maxima,
        },
        origin={
            "dataset": source["dataset"],
            "series_version": source["series_version"],
            "command": f"{found['program']['name']} {found['command']}",
            "options": found["program_options"],
        },
        lines=Attribution(
            tuple(found.get("attribution") or ()),
            tuple(found.get("terms_notice") or ()),
        ),
        page=page,
        result={
            "analysis": found["analysis"],
            "program": found["program"],
            "result": answer,
        },
    )


def handoff_analysis(variable: str) -> str:
    """The analysis whose annual maxima a hand-off takes by default."""
    return f"flood_frequency.{variable}"


def station_page(code: str) -> str | None:
    """The station's address in the deployment's GUI (``[nogat.gui]``); None without one."""
    base = environment.gui_addresses().get(environment.TOOL)
    return f"{base.rstrip('/')}/?station={code}" if base else None


def check_handoff(
    resolution: str,
    *,
    first_year: int | None,
    last_year: int | None,
    analysis: str | None,
    options: object,
) -> None:
    """
    Refuse the options of the other resolution and years in the wrong order.

    Raises
    ------
    ObserwatorValidationError
        ``details.option`` names the option.
    """
    others: Mapping[str, object] = (
        {"analysis": analysis, "options": options}
        if resolution == "daily"
        else {"first_year": first_year, "last_year": last_year}
    )
    for name, value in others.items():
        if value is not None:
            raise ObserwatorValidationError(
                message(
                    "commands.handoff_option_resolution",
                    option=name,
                    resolution="annual" if resolution == "daily" else "daily",
                ),
                details={"option": name},
            )
    if first_year is not None and last_year is not None and first_year > last_year:
        raise ObserwatorValidationError(
            message("commands.handoff_years", first=first_year, last=last_year),
            details={"option": "last_year", "value": last_year},
        )


def make_handoff(
    root: RootArg | None = None,
    /,
    *,
    station: str,
    variable: Variable = "Q",
    resolution: Resolution = "daily",
    first_year: int | None = None,
    last_year: int | None = None,
    analysis: str | None = None,
    options: Mapping[str, Any] | str | None = None,
    cancel: Cancel | None = None,
) -> dict[str, Any]:
    """
    Hand a station's series over to Hydrolog: ``nogat-handoff/1`` around ``hydrolog-series/1``.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default root.
    station : str
        Station code of a hydrological station.
    variable : {"Q", "H"}, optional
        Flow or water level.
    resolution : {"daily", "annual"}, optional
        The days of the hydrological years chosen, or the annual maxima that an
        analysis used.
    first_year, last_year : int or None, optional
        ``daily`` only: the hydrological years.
    analysis : str or None, optional
        ``annual`` only: the analysis, ``flood_frequency.<variable>`` by default.
    options : Mapping, str or None, optional
        ``annual`` only: changes of the analysis' options, as `compute_analysis` takes
        them. Without any the stored result serves, else it is computed.
    cancel : Cancel or None, optional
        Polled while a program runs; ``True`` kills it.

    Returns
    -------
    dict
        ``nogat-handoff/1``: ``producer``, ``subject``, ``provenance``, the series in
        ``payload``, the lines and, of the annual maxima, the analysis in ``result``.

    Raises
    ------
    ObserwatorValidationError
        For an option of the other resolution, years in the wrong order or an option
        the analysis does not let change.
    ObserwatorError
        ``not_found`` for an unknown station, one without the series or without a value
        in the years chosen; the errors of `compute_analysis`.
    """
    if variable not in HANDOFF_VARIABLES:
        raise _unlisted("variable", variable, HANDOFF_VARIABLES)
    if resolution not in RESOLUTIONS:
        raise _unlisted("resolution", resolution, RESOLUTIONS)
    check_handoff(
        resolution,
        first_year=first_year,
        last_year=last_year,
        analysis=analysis,
        options=options,
    )
    path = _data_root(root)
    snapshot = read_snapshot(path, station=station, every=True)

    def analyse(name: str) -> dict[str, Any]:
        found = None if options else stored_analysis(path, station, name)
        if found is None:
            found = compute_analysis(
                path, station=station, analysis=name, options=options, cancel=cancel
            )
        return analysis_document(found)

    return handoff_document(
        snapshot,
        station,
        read=lambda key: series_document(key, station, snapshot.series[key]),
        analyse=analyse,
        variable=variable,
        resolution=resolution,
        first_year=first_year,
        last_year=last_year,
        analysis=analysis,
    )


def handoff_document(
    snapshot: Snapshot,
    station: str,
    *,
    read: Callable[[str], Mapping[str, Any]],
    analyse: Callable[[str], Mapping[str, Any]],
    variable: str = "Q",
    resolution: str = "daily",
    first_year: int | None = None,
    last_year: int | None = None,
    analysis: str | None = None,
) -> dict[str, Any]:
    """
    The hand-off of `make_handoff`, its series and analysis read as the caller keeps them.

    Parameters
    ----------
    snapshot : Snapshot
        The data root's current versions.
    station : str
        The station.
    read : callable
        ``read(dataset)``: the station's series document (`series_document`).
    analyse : callable
        ``analyse(analysis)``: the station's analysis, stored or computed now
        (`analysis_document`); called for the annual maxima of a known station.
    variable, resolution, first_year, last_year, analysis
        As `make_handoff` takes them.

    Returns
    -------
    dict
        `daily_handoff` or `annual_handoff`, its ``page`` in the deployment's GUI.
    """
    known_station(snapshot, station)
    page = station_page(station)
    if resolution == "daily":
        return daily_handoff(
            snapshot,
            station,
            read,
            variable=variable,
            first_year=first_year,
            last_year=last_year,
            page=page,
        )
    found = analyse(analysis or handoff_analysis(variable))
    return annual_handoff(snapshot, station, found, variable=variable, page=page)


def _unlisted(
    option: str, value: object, allowed: tuple[str, ...]
) -> ObserwatorValidationError:
    return ObserwatorValidationError(
        message(
            "commands.invalid_value_option_allowed",
            text=value,
            name=option,
            choices=", ".join(allowed),
        ),
        details={"option": option, "value": str(value), "allowed": list(allowed)},
    )
