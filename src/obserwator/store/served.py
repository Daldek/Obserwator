"""
What a deployment shows of a data root: its versions, providers, lines and start view (ADR-065).

One answer in three places: the GUI's private ``api/session``, ``GET /api/v1/server`` of
``obserwator server`` and ``store info --contents``. Each is made here from the snapshot a
server keeps (`obserwator.store.snapshot.Snapshot`) and the instance it applies (ADR-025);
nothing is read from the root but the lines its current catalogs were written with.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from obserwator._camels import RELEASES
from obserwator.attribution import (
    Attribution,
    Origin,
    attribution,
    fillable,
    filled,
    fills,
    origins,
    provider_origin,
    release_line,
)
from obserwator.captures import origin_used, private_datasets
from obserwator.datasets import (
    ProviderDescriptor,
    get_dataset,
    get_provider,
    providers,
)
from obserwator.exceptions import ObserwatorError
from obserwator.instance import Instance, provider_of_code
from obserwator.messages import message
from obserwator.store.analysis_registry import analysis_definitions
from obserwator.store.cards import catalog_lines
from obserwator.store.reader import CATCHMENTS
from obserwator.store.snapshot import (
    Snapshot,
    Version,
    _version,
    profile_datasets,
    read_snapshot,
    series_datasets,
    served_providers,
)

__all__ = [
    "ANALYSES_SLOTS",
    "current_analyses",
    "instance_state",
    "private_inputs",
    "read_contents",
    "refuse_private",
    "root_contents",
    "served_catchments",
    "served_origins",
    "shown_datasets",
    "shown_lines",
    "shown_providers",
]

_LOG = logging.getLogger(__name__)

ANALYSES_SLOTS: Mapping[str, str] = {
    provider.id: f"analyses:{provider.key_prefix}.analyses"
    for provider in providers()
    if provider.adapter.joins is None
    and {definition.kind for definition in analysis_definitions()}
    & set(provider.adapter.kinds)
}
"""The stored analyses of each provider whose stations an analysis applies to (ADR-016:
hydrological and meteorological ones), as `current_version` names them; none of a
provider without such stations (PIG-PIB's groundwater, ADR-035) nor of one whose stations
are another provider's (CAMELS-PL, ADR-036)."""
PROVIDER_ORIGINS: Mapping[str, tuple[Origin, ...]] = {
    provider.id: provider.adapter.origins for provider in providers()
}
"""The origins of each provider's data (``obserwator.attribution``), a provider fed by
files among them (ADR-033), dropped when the deployment does not serve it (ADR-025,
`served_providers`); PMAXTP's follows ``pmaxtp``, the borders' stay."""
STRIP_ORIGINS: tuple[Origin, ...] = ("cmems", "camels_cz", "era5_land")
"""The origins whose lines the kit's strip shows though it does not know them itself
(its S, P, C, W, G and Z): Copernicus Marine's CM (Nogat DEV-20.14, ADR-047), CAMELS-CZ's
LC and LCP and ERA5-Land's EL (ADR-073), declared in ``screen_lines`` while the
deployment serves them."""

_SHORT: Mapping[str, Mapping[str, str]] = {
    str(message("legal.camels_cz_attribution")): {
        "short": str(message("legal.camels_cz_screen_attribution"))
    }
}
"""The short form of a line of `STRIP_ORIGINS` where it has one."""


def private_inputs(station: str) -> frozenset[str]:
    """
    The private datasets that analyses of a station may read (ADR-030 D5).

    A product of a private source is left out of the public surfaces, a stored or a
    computed analysis too; the command line and the library give it.
    """
    provider = provider_of_code(station)
    read = {
        key
        for definition in analysis_definitions()
        for key in definition.datasets()
        if get_dataset(key).provider == provider
    }
    return frozenset(item.key for item in private_datasets() if item.key in read)


def refuse_private(
    analysis: str, datasets: Iterable[str], private: Collection[str]
) -> None:
    """
    Refuse an analysis that read, or would read, a private dataset.

    Raises
    ------
    ObserwatorError
        ``not_found`` (``details.option`` ``analysis``, ``details.reason`` ``private``).
    """
    dataset = next((key for key in datasets if key in private), None)
    if dataset is not None:
        raise ObserwatorError(
            message("analyses.private", analysis=analysis, dataset=dataset),
            code="not_found",
            details={"option": "analysis", "value": analysis, "reason": "private"},
        )


def camels_screen_line(line: str, version: str, doi: str) -> dict[str, object]:
    """
    CAMELS-PL's L of a release as the strip declares it (Nogat DEV-20.5, ECO-100).

    Parameters
    ----------
    line : str
        L in full, byte for byte as the products carry it.
    version, doi : str
        The release's version and DOI.

    Returns
    -------
    dict
        ``text`` (L), ``short`` (LK „Źródło: CAMELS-PL <version>, CC BY 4.0”) and
        ``links``: the release's DOI and the licence.
    """
    return {
        "text": line,
        "short": str(message("legal.camels_screen_attribution", version=version)),
        "links": [
            [
                f"{message('legal.camels_short_name')} {version}",
                f"https://doi.org/{doi}",
            ],
            ["CC BY 4.0", get_provider("CAMELS").license.url],
        ],
    }


def _camels_lines(
    shown: Sequence[ProviderDescriptor],
    strip: Sequence[Mapping[str, object]],
    placed: Sequence[str],
) -> list[dict[str, object]]:
    """
    CAMELS-PL's lines for the strip: L of the catchments, of every other release, and LP.

    While its data are not served and it placed no gauge (``placed``, ADR-081), those of the
    catchments alone.

    The catalog, the series and the catchments of a data root are built each on its own,
    so they may come from different releases; the strip shows only the lines the data in
    view carry (DEV-20.12).
    """
    declared = [dict(line) for line in strip]
    if not placed and not any(provider.id == "CAMELS" for provider in shown):
        return declared
    processed: dict[str, object] = {
        "text": str(message("legal.camels_processed_attribution"))
    }
    texts = {line["text"] for line in declared}
    return [
        *(line for line in declared if line != processed),
        *(
            camels_screen_line(text, item.version, item.doi)
            for item in reversed(RELEASES)
            if (text := release_line(item.version)) not in texts
        ),
        processed,
    ]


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


def _uses_hydro_imgw(snapshot: Snapshot, public: bool) -> bool:
    """
    Whether a site uses hydro.imgw.pl: it asks or shows a source, or a station is from it.

    Its lines name its terms, which a page prints for every origin listed.
    """
    return origin_used("imgw_hydro", public=public) or any(
        "imgw_hydro"
        in get_provider(feature.provider).adapter.station_origins(feature.properties)
        for feature in snapshot.features.values()
        if feature.provider == "IMGW"
    )


def _without_release(snapshot: Snapshot, instance: Instance | None) -> tuple[str, ...]:
    """
    The served providers whose line names a release the data root holds none of.

    CAMELS-PL's L cites the exact release its data come from (ADR-036): without a
    catalog or a series of it in the root nothing fills it, so the provider holds no
    data. Such a provider is not listed, and its L, which would show only the table's
    placeholders, is never served (#8, as `commands._found_w` gives no L without a
    root). PIG-PIB's W is not such a line: a product fills it with the days of its own
    data (ADR-035).
    """
    return tuple(
        provider
        for provider in served_providers(instance)
        if fills(get_provider(provider).license.attribution) == "L"
        and provider not in snapshot.catalogs
        and not any(get_dataset(key).provider == provider for key in snapshot.series)
    )


def shown_providers(
    snapshot: Snapshot, instance: Instance | None
) -> tuple[ProviderDescriptor, ...]:
    """The providers a deployment names, the featured one first (`served_providers`, #8)."""
    empty = _without_release(snapshot, instance)
    return tuple(
        get_provider(provider)
        for provider in served_providers(instance)
        if provider not in empty
    )


def shown_datasets(
    shown: Sequence[ProviderDescriptor], instance: Instance | None
) -> tuple[str, ...]:
    """
    The series datasets a deployment serves of the providers shown, then the profiles it names.

    In the registry's order; a series of a private source is not among them, nor one
    under the E-OBS data policy on an instance without ``e_obs`` (`series_datasets`).
    """
    names = {provider.id for provider in shown}
    e_obs = instance is not None and instance.e_obs
    return tuple(
        key
        for key in (*series_datasets(e_obs), *profile_datasets())
        if get_dataset(key).provider in names
    )


def current_analyses(root: Path) -> dict[str, Version]:
    """The current stored analyses of each provider that has them (ADR-016)."""
    return {
        provider: version
        for provider, slot in ANALYSES_SLOTS.items()
        if (version := _version(slot, root)) is not None
    }


def read_contents(root: Path) -> dict[str, Any]:
    """`root_contents` of a data root on the reader's own computer: every version it has."""
    snapshot = replace(
        read_snapshot(root, every=True),
        analyses=current_analyses(root),
        catchments={
            provider: version
            for provider, item in CATCHMENTS.items()
            if (version := _version(item.slot, root)) is not None
        },
    )
    return root_contents(snapshot, None)


def root_contents(snapshot: Snapshot, instance: Instance | None) -> dict[str, Any]:
    """
    The versions a data root serves now, by what they hold.

    ``catalogs``: each provider's station catalog; ``series`` and ``profiles``: each
    dataset's version with its ``year_type`` and how many ``stations`` it holds;
    ``analyses``: each provider whose stations an analysis applies to
    (`ANALYSES_SLOTS`), null without any stored, with the versions of the programs
    that computed them; ``catchments_by_provider``: the catchments of the hydrological
    stations of each provider that has them (ADR-037, ADR-076), with the ``source_name``
    and the ``release`` of the collection they come from; ``catchments``: IMGW-PIB's
    among them, null without any.
    """
    catchments = {
        provider: {
            **version.to_dict(),
            "release": version.release,
            "provider": provider,
            "source_name": item.collection,
        }
        for provider, item in CATCHMENTS.items()
        if (version := served_catchments(snapshot, instance, provider)) is not None
    }
    return {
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
            else {**version.to_dict(), "programs": version.programs}
            for provider in ANALYSES_SLOTS
            if instance is None or instance.serves(provider)
        },
        "catchments": catchments.get("IMGW"),
        "catchments_by_provider": catchments,
    }


def served_catchments(
    snapshot: Snapshot, instance: Instance | None, provider: str | None
) -> Version | None:
    """
    The current catchments of a provider's gauges, as the deployment serves them.

    They follow that provider (ADR-037) and, where the collection they come from is a
    provider under a stricter licence, that one too (`CatchmentsSlot.follows`,
    ADR-076): none while either is not served. A reader on the root's own computer
    (`read_contents`) has every one.
    """
    item = CATCHMENTS.get(provider or "")
    if item is None:
        return None
    if not snapshot.every and not {item.provider, item.follows} <= set(
        served_providers(instance)
    ):
        return None
    return snapshot.catchments.get(item.provider)


def shown_lines(
    snapshot: Snapshot,
    instance: Instance | None,
    *,
    catchments: Sequence[str] = (),
    strip: Sequence[Mapping[str, object]] = (),
    public: bool = False,
) -> dict[str, Any]:
    """
    The attribution lines of what a deployment serves, as a page needs them (ADR-012).

    ``origins``: the lines of each origin, PIG-PIB's W and CAMELS-PL's L filled as its
    current catalog's (`catalog_lines`); ``order`` and ``terms_order``: every line in
    the order of the standard, the featured provider's first; ``fillable``: the
    formulas among them whose filled lines take their place (ADR-035, ADR-036);
    ``screen_lines``: those the kit's strip shows beside its own (each provider fed by
    files: its line, Nogat kit 1.2.0, ADR-033; ``strip``; CAMELS-PL's L of every release
    and LP while its data are served; CM while Copernicus Marine is served,
    `STRIP_ORIGINS`). No line or formula with the table's placeholders of a
    release (``<version>``, ``<year>``, ``<doi>``) is among them: where no catalog or
    series fills CAMELS-PL's L, the filled ones of the catchments and of the gauges it
    placed (ADR-081) stand for it, else its origins are left out (#8).

    Parameters
    ----------
    snapshot : Snapshot
        The current versions.
    instance : Instance or None
        The instance the deployment applies.
    catchments : sequence of str, optional
        The lines of the catchments served (ADR-037).
    strip : sequence of mapping, optional
        Their lines as the strip declares them.
    public : bool, optional
        Whether the answers go out to anybody: hydro.imgw.pl's lines are there only
        while the site uses it (`_uses_hydro_imgw`).
    """
    listed_all = tuple(
        origin
        for origin in served_origins(instance)
        if origin != "imgw_hydro" or _uses_hydro_imgw(snapshot, public)
    )
    empty = _without_release(snapshot, instance)
    shown = shown_providers(snapshot, instance)
    first = (
        Attribution()
        if instance is None or instance.featured is None
        else attribution(provider_origin(instance.featured))
    )
    # A provider's own L or W alone: the citation of CAMELS-PL belongs to the stations of
    # IMGW-PIB it placed (ADR-081), which a page counts by their ``location_source``.
    catalogs = {
        provider_origin(provider.id): catalog_lines(snapshot, provider.id)
        for provider in shown
        if fillable(provider.license.attribution)
    }
    unfilled = {get_provider(provider).license.attribution for provider in empty}
    placed = tuple(
        line
        for provider in shown
        if provider.adapter.located_by
        for line in catalog_lines(snapshot, provider.id).attribution
    )
    standing = Attribution(filled((*catchments, *placed)))

    def stood_for(origin: Origin) -> bool:
        """Whether the filled L of catchments or placed gauges stands for an origin's."""
        return bool(standing) and bool(unfilled & set(attribution(origin).attribution))

    without = {origin for provider in empty for origin in PROVIDER_ORIGINS[provider]}
    listed = tuple(o for o in listed_all if o not in without or stood_for(o))
    every = attribution(*listed)

    def lines_of(origin: Origin) -> Attribution:
        """An origin's lines, a provider's with the filled W or L of its catalog."""
        lines = attribution(origin)
        found = catalogs.get(origin) or (standing if stood_for(origin) else None)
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
    return {
        "origins": {origin: lines_of(origin).fields() for origin in listed},
        "order": list(dict.fromkeys(order)),
        "terms_order": list(dict.fromkeys([*first.terms_notice, *every.terms_notice])),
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
            *_camels_lines(shown, strip, placed),
            *(
                {"text": line, **_SHORT.get(line, {})}
                for origin in STRIP_ORIGINS
                if origin in listed
                for line in attribution(origin).attribution
            ),
        ],
    }


# --- the instance ---------------------------------------------------------------------------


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
            _LOG.warning(
                "%s", message("instance.empty_start", view=instance.start_view)
            )
        if len(_STARTS) > 16:
            _STARTS.clear()
        _STARTS[key] = found
    return found


def instance_state(
    instance: Instance | None, snapshot: Snapshot
) -> dict[str, Any] | None:
    """
    How a declared instance shapes what is shown (ADR-025 D7): never a path of the server.

    ``others_opacity`` (the opacity of the other providers' stations while they are
    faded), ``providers`` (the state of each provider served, the featured one first),
    ``start`` (``view`` and ``box`` [west, south, east, north] or null for the whole
    data set), ``area`` (``mode``, ``box`` and ``bounds`` of the map in ``clip``) and
    whether ``pmaxtp`` and the ``current`` data are served; null without
    ``[obserwator.instance]`` (also while the servers' own filter only leaves out the
    providers off by default, ADR-034).
    """
    if instance is None or not instance.declared:
        return None
    view, box = _start(instance, snapshot) if snapshot.error is None else ("all", None)
    area = instance.area
    return {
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
        },
        "pmaxtp": instance.pmaxtp,
        "current": any(
            instance.serves(item.id) for item in providers() if item.adapter.current
        ),
    }
