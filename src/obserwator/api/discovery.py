"""
``GET /api/v1/server``: what ``obserwator server`` serves, ``nogat-server/1`` (ADR-044).

Schema: ``schemas/nogat/server-1.schema.json``.

One service, Obserwator's: its ``version`` (the package's, as ``/health`` reports it),
``api`` ``{"1": "../v1"}`` and ``ogcapi`` ``../../ogcapi/``, relative to the document so that
they hold behind a prefix (Nogat AGI-6.7), and ``capabilities``, each only when served:

- ``stations``: a station collection of the OGC API (a served provider's current
  catalog in the data root, `obserwator.api.ogcapi.station_layers`);
- ``current``: current data of a served provider (IMGW-PIB's ``current *``, or a pair
  ``current read`` reads whole, none of whose sources is private, ADR-043);
- ``series``: a current series of a served dataset, none of whose sources is private
  (`obserwator.api.publication`), in the data root;
- ``hec-table``: a current series ``series hec`` converts, of a dataset with a HEC type
  (ADR-045 D2), served as ``series`` is; and ``hec-dss`` while the extra ``hec`` is
  installed too (``hecdss`` found, read at run time);
- ``analyses``: stored analyses of a served provider in the data root (ADR-016).

``gui`` is ``[nogat.gui] obserwator`` of ``nogat.toml`` (DEV-15.4); ``instance`` the
title and featured provider of a declared ``[obserwator.instance]``; ``terms`` the
operator's own regulamin, which the deployment's GUI serves at ``terms.html`` (ADR-042,
``[obserwator.instance] terms``), with its version from its
first lines (``Wersja X.Y``), absent where there is none; ``attribution`` and
``terms_notice`` the lines of the served providers: those of their current station
catalogs, IMGW-PIB's current data and PMAXTP where served. A server that serves a front
names no ``gui`` and no ``terms``: they are the front's to give (Nogat AGI-6.7).

Beside the standard's fields a page that shows Obserwator's data finds Obserwator's own
(ADR-065, `obserwator.store.served`): ``providers``, the ids of those shown, the featured
one first, and ``datasets``, the keys of the series and profiles served (each described by
``datasets providers`` and ``datasets list``); ``lines``, the attribution lines of each
origin, their order and those a map's strip shows; ``compute``, the programs of the
analyses with their versions (null for one that cannot compute) and the bounds of a
computation; and in ``instance`` its states of the providers, start view, area
(`instance area` gives its outline), PMAXTP and current data.

What needs the data root is made in the background, once per snapshot the server keeps
(`Computing.described`): no request reads the root. Until the first reading ends the
document has ``pending``, the names of the fields still missing (`PENDING`; providers,
datasets, lines, compute) or not complete (the others); after it, no such field.
"""

from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import tuga

from obserwator import _environment as environment
from obserwator import _version
from obserwator.api import _current
from obserwator.api.caching import pointers, series_pointers
from obserwator.api.computing import Computing, Kept
from obserwator.api.front import front_keys, serves_public
from obserwator.api.instance import served_instance
from obserwator.api.ogcapi import data_root, station_layers
from obserwator.api.publication import guard as publication_guard
from obserwator.attribution import Attribution, attribution
from obserwator.captures import origin_used
from obserwator.commands import _GROUP_PROVIDERS
from obserwator.config import check_config, check_root_layout, settings
from obserwator.datasets import (
    builds_series,
    check_provider_files,
    datasets,
    providers,
)
from obserwator.exceptions import ObserwatorError
from obserwator.gui._analyses import PROCESSES, TIMEOUT_S
from obserwator.gui._catchments import screen_lines
from obserwator.gui._root import DataRoot
from obserwator.instance import Instance
from obserwator.messages import message
from obserwator.store.served import (
    instance_state,
    shown_datasets,
    shown_lines,
    shown_providers,
)
from obserwator.store.snapshot import Snapshot

__all__ = ["server_document"]

TOOL = "obserwator"
OGCAPI = "../../ogcapi/"
CAPABILITIES = ("stations", "current", "series", "hec-table", "hec-dss", "analyses")
"""Obserwator's words of ``capabilities``, in their order."""
PENDING = (
    "capabilities",
    "instance",
    "attribution",
    "terms_notice",
    "providers",
    "datasets",
    "lines",
    "compute",
)
"""The fields that are missing or not complete until the data root is read."""
TERMS_PAGE = "terms.html"
HEC_DSS_MODULE = "hecdss"
"""The module of the extra ``hec`` (HEC's ``hecdss``), which writes HEC-DSS files."""
_VERSION_LINE = re.compile(
    re.escape(str(message("api.terms_version", lang="pl", version="0.0"))).replace(
        re.escape("0.0"), r"(?P<version>[0-9]+\.[0-9]+)"
    )
)
"""The version line at the head of a regulamin, whose text is Polish (DEV-15.7)."""


def _serves(instance: Instance | None, provider: str) -> bool:
    return instance is None or instance.serves(provider)


def _served_dataset(instance: Instance | None, key: str) -> bool:
    """A dataset of a served provider the server serves: neither restricted nor private."""
    if instance is not None and not instance.serves_dataset(key):
        return False
    try:
        publication_guard({"dataset": key})
    except ObserwatorError:
        return False
    return True


def _series(root: Path, instance: Instance | None, *, hec: bool = False) -> bool:
    """
    Whether the data root holds a current series the server serves.

    With ``hec``, a series of a dataset with a HEC type, the only ones ``series hec``
    converts (`DatasetDescriptor.hec_type`, ADR-045 D2).
    """
    for descriptor in datasets():
        if not builds_series(descriptor) or not _serves(instance, descriptor.provider):
            continue
        if hec and descriptor.hec_type is None:
            continue
        if not _served_dataset(instance, descriptor.key):
            continue
        if any(sha is not None for _, sha in series_pointers(root, descriptor.key)):
            return True
    return False


def _analyses(root: Path, instance: Instance | None) -> bool:
    """Whether the data root holds stored analyses of a served provider (ADR-016)."""
    slots = (
        f"analyses:{owner.key_prefix}.analyses"
        for owner in providers()
        if owner.adapter.joins is None and _serves(instance, owner.id)
    )
    return any(sha is not None for _, sha in pointers(root, slots))


def _current_served(instance: Instance | None) -> bool:
    """
    Whether a served provider's current data are served.

    IMGW-PIB's ``current *``, or a pair ``current read`` reads whole whose sources are
    not private (`obserwator.api._current.served_pairs`).
    """
    group = _GROUP_PROVIDERS.get("current")
    if group is not None and _serves(instance, group):
        return True
    return bool(_current.served_pairs(instance))


def capabilities(
    root: Path | None, instance: Instance | None, snapshot: Snapshot | None
) -> list[str]:
    """
    What the server serves, in Obserwator's words of ``nogat-server/1``, in their order.

    Parameters
    ----------
    root : Path or None
        The server's usable data root (`obserwator.api.ogcapi.data_root`).
    instance : Instance or None
        The instance the server applies.
    snapshot : Snapshot or None
        What the server keeps of that root; None without it.
    """
    series = root is not None and _series(root, instance)
    hec = series and root is not None and _series(root, instance, hec=True)
    found = {
        "stations": bool(station_layers(root, instance, snapshot)),
        "current": _current_served(instance),
        "series": series,
        "hec-table": hec,
        "hec-dss": hec and importlib.util.find_spec(HEC_DSS_MODULE) is not None,
        "analyses": root is not None and _analyses(root, instance),
    }
    return [word for word, served in found.items() if served]


def terms(instance: Instance | None) -> dict[str, str] | None:
    """
    The regulamin the deployment's GUI serves and its version; None without one.

    The instance's own (``[obserwator.instance] terms``, ADR-025 D9) at ``terms.html`` of
    the GUI at ``[nogat.gui] obserwator``. Its version is the first ``Wersja X.Y`` of its
    text.
    """
    address = environment.gui_addresses().get(TOOL)
    if not address or instance is None or instance.terms is None:
        return None
    found = _VERSION_LINE.search(instance.terms.text)
    if found is None:
        return None
    return {"url": urljoin(address, TERMS_PAGE), "version": found["version"]}


def _lines(
    root: Path | None,
    instance: Instance | None,
    snapshot: Snapshot | None,
    *,
    public: bool,
) -> Attribution:
    """The lines of the served providers' catalogs, current data and PMAXTP."""
    lines = Attribution()
    for layer in station_layers(root, instance, snapshot):
        lines |= layer.lines
    group = _GROUP_PROVIDERS.get("current")
    if group is not None and _serves(instance, group):
        lines |= attribution("imgw")
        if origin_used("imgw_hydro", public=public):
            lines |= attribution("imgw_hydro")
    if instance is None or instance.pmaxtp:
        lines |= attribution("pmaxtp")
    return lines


@dataclass(frozen=True)
class _Described:
    """What the document takes from the data root, made once per snapshot (`_describe`)."""

    capabilities: frozenset[str]
    lines: Attribution
    state: dict[str, Any] | None
    own: dict[str, Any]


def _describe(
    root: Path, instance: Instance | None, public: bool, kept: Kept
) -> _Described:
    """
    The parts of the document that need the data root, from the snapshot kept.

    It runs in a thread of its own, so `serves_public`, which may read the key file, is
    asked by the caller.

    Raises
    ------
    ObserwatorError
        Why the root could not be read.
    """
    if kept.snapshot.error is not None:
        raise kept.snapshot.error
    return _Described(
        frozenset(capabilities(root, instance, kept.snapshot)),
        _lines(root, instance, kept.snapshot, public=public),
        instance_state(instance, kept.snapshot),
        _own(instance, kept, public=public),
    )


def _own(instance: Instance | None, kept: Kept, *, public: bool) -> dict[str, Any]:
    """Obserwator's own fields of the service."""
    snapshot, held = kept.snapshot, kept.catchments
    shown = shown_providers(snapshot, instance)
    return {
        "providers": [provider.id for provider in shown],
        "datasets": list(shown_datasets(shown, instance)),
        "lines": shown_lines(
            snapshot,
            instance,
            catchments=() if held is None else held.index.lines.attribution,
            strip=() if held is None else screen_lines(held),
            public=public,
        ),
        "compute": {
            "programs": dict(kept.programs),
            "processes": PROCESSES,
            "timeout_s": TIMEOUT_S,
        },
    }


def begin(instance: Instance | None, computing: Computing) -> None:
    """Have the data root read and described as the server starts, in the background."""
    root = data_root()
    if root is not None:
        computing.described(root, partial(_describe, root, instance, serves_public()))


def root_to_prepare() -> DataRoot:
    """
    The data root as this server would read it, for ``obserwator server --prepare``.

    With the server's own settings and instance, which decide what is served and so what
    is read; no key is needed, as no request is answered.

    Raises
    ------
    ObserwatorError
        A problem of ``nogat.toml`` or its instance; ``store_unavailable``
        (``details.reason`` ``not_configured``, ``root_invalid``) without a data root the
        server can use.
    """
    check_config()
    check_provider_files()
    instance = served_instance()
    root, variable = settings.root, "OBSERWATOR_ROOT"
    if root is None or not root.is_absolute():
        unset = root is None
        raise ObserwatorError(
            message("api.root_not_configured", variable=variable)
            if unset
            else message("api.root_must_be_absolute", variable=variable),
            code="store_unavailable",
            details={"reason": "not_configured" if unset else "root_invalid"},
        )
    check_root_layout(root)
    return DataRoot(root, scope=instance)


def server_document(
    instance: Instance | None, computing: Computing
) -> tuple[dict[str, Any], Attribution, tuple[object, ...]]:
    """
    The document ``nogat-server/1`` of this server.

    Parameters
    ----------
    instance : Instance or None
        The instance the server applies (`obserwator.api.instance.served_instance`).
    computing : Computing
        What the server keeps of its data root.

    Returns
    -------
    tuple of (dict, Attribution, tuple)
        The document, its lines and what its ETag is made from beside its bytes: the
        instance's key and the regulamin's version.
    """
    root = data_root()
    made = None
    if root is not None:
        made = computing.described(
            root, partial(_describe, root, instance, serves_public())
        )
    # Current data need no root, so they are told while it is read
    held = set(capabilities(None, instance, None))
    if made is not None:
        held |= made.capabilities - {"current"}
    described: dict[str, Any] = {}
    if instance is not None and instance.declared:
        named = {"title": instance.title, "featured_provider": instance.featured}
        described = {name: value for name, value in named.items() if value}
        if made is not None:
            described |= made.state or {}
    fronted = front_keys() is not None
    regulamin = None if fronted else terms(instance)
    lines = (
        _lines(None, instance, None, public=serves_public())
        if made is None
        else made.lines
    )
    document = tuga.server_document(
        [
            tuga.Service(
                tool=TOOL,
                version=_version.__version__,
                capabilities=[word for word in CAPABILITIES if word in held],
                ogcapi=OGCAPI,
                gui=None if fronted else environment.gui_addresses().get(TOOL) or None,
                instance=described or None,
                terms=regulamin,
                attribution=lines.attribution or None,
                terms_notice=lines.terms_notice or None,
            )
        ]
    )
    [service] = document["services"]
    if made is not None:
        service.update(made.own)
    elif root is not None:
        declared = instance is not None and instance.declared
        service["pending"] = [
            name for name in PENDING if name != "instance" or declared
        ]
    key = None if instance is None else instance.key
    version = None if regulamin is None else regulamin["version"]
    return document, lines, (key, version)
