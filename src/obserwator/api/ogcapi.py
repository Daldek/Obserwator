"""
OGC API – Features of ``obserwator server`` at ``/ogcapi/`` (ADR-044).

Part 1, Core, with the queryables of Part 3, in GeoJSON with an OpenAPI 3.0 definition, every coordinate in CRS84 (WGS 84
longitude and latitude): the landing page ``/ogcapi/``, ``conformance``, ``api``,
``collections``, ``collections/{collectionId}``, its ``queryables``, ``items`` and
``items/{featureId}``. The links are absolute, made from the request's scheme and
``Host`` (QGIS takes an ``href`` as it is); behind a proxy the scheme of
``X-Forwarded-Proto`` from the local proxy only, as uvicorn takes it, and never
``X-Forwarded-Host``, which a client could set to poison a shared cache. A front with
its key also sends the prefix it serves the API under (`obserwator.api.front.link_to`),
so one answer reads right at this server's own address and at a front's, which serves
the collections of several tools at one address (Nogat AGI-6.9); the collections' ids
are unique in the ecosystem and stand in its registry.

Collections, each only as the instance serves it (ADR-025 D3):

- ``stations-<provider>`` (the provider's identifier in lower case, ``stations-imgw``):
  one per served provider whose current station catalog the data root holds; a feature
  per station the instance keeps (`obserwator.instance.Instance.keeps`; null geometry
  without a location), the station's code its ``id``, the catalog's properties flat (a
  scalar as it is, an object or a list as compact JSON text, every property of the
  collection in every feature, null where a station has none), the facts of such an
  object each as a property of its own too (`obserwator.api._flat`), ``provider`` and
  ``datasets`` and ``profiles``: the keys of the current series, hourly ones too, and of
  the profile datasets that hold the station, joined with ``;``, and ``first_year`` and
  ``last_year`` of its record in any of them, as the GUI's station layer has them.
- ``latest-<provider>-<kind>`` (``latest-imgw-hydro``): one per pair ``current read``
  reads whole (ADR-043; `obserwator.api._current.served_pairs`: not ČHMÚ's
  meteorological data, read per station only) whose provider is served, none of whose
  sources is ``private`` (ADR-030 D5) and whose catalog the data root holds; from the
  server's snapshot of the whole reading, at most 600 s old, in either mode
  (`obserwator.api.public.LiveCache`, one code path for every provider): a feature per
  station of the catalog with a reading, at its point, with ``name``, ``river`` where
  the catalog knows rivers, per variable its
  value, ``<variable>_unit``, ``<variable>_time`` (UTC) and, of a sum,
  ``<variable>_period`` (its ISO 8601 duration, null for a station without it), of
  IMGW-PIB's gauges ``water_state`` as ``current hydro-states`` gives it and
  ``water_state_fetched_at`` (null: hydro.imgw.pl's map did not answer), of its
  meteorological stations ``precipitation_class``
  (`obserwator.api._current.precipitation_class`), one
  ``tier`` (every row of ``current read`` is ``operational``) and ``fetched_at``, the
  time of the server's snapshot.

Each collection's ``description`` carries its provider's lines (a ``latest-*`` one's
first the words „dane operacyjne, niezweryfikowane”, DEV-20.8) and its ``rel="license"``
links the provider's licence and terms; each ``items`` answer and each feature carry
``attribution`` and ``terms_notice`` beside ``features`` (DEV-20.5). ``items`` pages by
``limit`` (default 1,000, at most 10,000, a larger one being the maximum) and ``offset``,
with ``numberMatched``, ``numberReturned`` and a ``next`` link; ``bbox`` keeps the
features inside and those without a location, as the standard asks; ``datetime`` is
checked and matches every feature, none having a temporal geometry; ``kind`` keeps the
features of one kind (Part 1, 7.15.5), the one queryable of every collection. A parameter the
definition does not name, or a value it does not allow, is ``400`` ``validation_error``;
an unknown collection or feature ``404``, its hint naming where the collections or the
features are listed. Ready for WFS: one feature source per collection, flat properties
of one schema per collection, stable ids. Answers carry the caching headers of their
class (`obserwator.api.caching`): ``catalog``, the features of ``stations-*``
``current_series``, those of ``latest-*`` ``current_data``.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import URL
from tuga import Provided

from obserwator import _version
from obserwator._jsonable import iso_utc
from obserwator.api import _current
from obserwator.api._flat import flat_fields
from obserwator.api.caching import Caching, cached
from obserwator.api.computing import Computing
from obserwator.api.errors import accept_language
from obserwator.api.front import link_to
from obserwator.api.instance import served_instance
from obserwator.api.public import LiveCache
from obserwator.attribution import Attribution, attribution
from obserwator.config import settings
from obserwator.current import CurrentReading, CurrentRow
from obserwator.datasets import KINDS, ProviderDescriptor, providers
from obserwator.exceptions import ObserwatorError, ObserwatorValidationError
from obserwator.gui._live import CURRENT_RETRY_S
from obserwator.instance import Instance
from obserwator.messages import Lang, message
from obserwator.models import HydroState
from obserwator.store import store_info
from obserwator.store.export import _STATION_COLUMNS, _catalogs, _compact
from obserwator.store.snapshot import Snapshot, record_years
from obserwator.store.types import CommandResult

__all__ = [
    "CONFORMANCE",
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "data_root",
    "router",
    "station_layers",
]

router = APIRouter(prefix="/ogcapi", include_in_schema=False)

CONFORMANCE = (
    "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/core",
    "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/geojson",
    "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/oas30",
    "http://www.opengis.net/spec/ogcapi-features-3/1.0/conf/queryables",
    "http://www.opengis.net/spec/ogcapi-features-3/1.0/conf/queryables-query-parameters",
)
"""The conformance classes: Part 1's Core, GeoJSON and OpenAPI 3.0, Part 3's queryables
as parameters of ``items`` (not its ``filter``)."""
CRS84 = "http://www.opengis.net/def/crs/OGC/1.3/CRS84"
DEFAULT_LIMIT = 1000
"""The features of a page without ``limit``: a provider's stations in one page or two."""
MAX_LIMIT = 10000
"""The most features of a page; a larger ``limit`` is this one (Part 1, Req. 22 C)."""
JSON = "application/json"
GEOJSON = "application/geo+json"
OPENAPI = "application/vnd.oai.openapi+json;version=3.0"
SCHEMA = "application/schema+json"
QUERYABLES = "http://www.opengis.net/def/rel/ogc/1.0/queryables"
"""The relation of a link to a collection's queryables."""
STATIONS = "stations"
LATEST = "latest"
_LAYERS_KEPT = 32
"""How many collections' features stay in memory, the least recently served going."""
_DATE_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})"
)
_ITEMS = ("limit", "offset", "bbox", "datetime", "kind", "f")
"""The parameters of ``items``: Part 1's, ``offset`` of the ``next`` links, the
queryable ``kind`` and ``f``."""
_KIND_SCHEMA = {
    "title": "Kind",
    "description": "The station's kind",
    "type": "string",
    "enum": list(KINDS),
}
"""The schema of the queryable ``kind``, the same as of its parameter (Part 3, Req. 4)."""


# --------------------------------------------------------------------------
# What the server serves
# --------------------------------------------------------------------------


def data_root() -> Path | None:
    """The server's data root when it is set, absolute and of a layout this version reads."""
    root = settings.root
    if root is None or not root.is_absolute():
        return None
    try:
        info = store_info(root)
    except ObserwatorError:
        return None
    return info.root if info.supported else None


def _serves(instance: Instance | None, provider: str) -> bool:
    return instance is None or instance.serves(provider)


def _instance_key(instance: Instance | None) -> str | None:
    return None if instance is None else instance.key


@dataclass(frozen=True)
class _Layer:
    """
    The features of one collection, made once per what they were made from.

    Attributes
    ----------
    features : tuple of dict
        GeoJSON features with flat properties, in the catalog's or the reading's order.
    ids : Mapping of str to int
        The place of each feature by its ``id``.
    bbox : tuple of float or None
        West, south, east, north of the located features; None without any.
    lines : Attribution
        The lines of the data the features hold.
    inputs : tuple
        What the features were made from: part of the ETags.
    """

    features: tuple[dict[str, Any], ...]
    ids: Mapping[str, int]
    bbox: tuple[float, float, float, float] | None
    lines: Attribution
    inputs: tuple[object, ...]


_layers: OrderedDict[Hashable, _Layer | None] = OrderedDict()
_layers_lock = threading.Lock()


def _layer(key: Hashable, build: Callable[[], _Layer | None]) -> _Layer | None:
    """A collection's features from memory, else made by ``build`` and kept."""
    with _layers_lock:
        if key in _layers:
            _layers.move_to_end(key)
            return _layers[key]
    made = build()
    with _layers_lock:
        _layers[key] = made
        _layers.move_to_end(key)
        while len(_layers) > _LAYERS_KEPT:
            _layers.popitem(last=False)
    return made


def _bbox(
    features: Iterable[Mapping[str, Any]],
) -> tuple[float, float, float, float] | None:
    points = [
        cast("Sequence[float]", f["geometry"]["coordinates"])
        for f in features
        if f["geometry"] is not None
    ]
    if not points:
        return None
    longitudes = [p[0] for p in points]
    latitudes = [p[1] for p in points]
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def _flat(value: object) -> object:
    """A property as a feature holds it: a scalar as it is, else compact JSON text."""
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return _compact(value)


def _stations(
    root: Path,
    owner: ProviderDescriptor,
    instance: Instance | None,
    snapshot: Snapshot,
) -> _Layer | None:
    """The stations of a provider's current catalog the instance keeps; None without."""
    if owner.id not in snapshot.catalogs:
        return None
    # The series, years and profiles of each station, as the kept snapshot has them
    # (ADR-065): it names every version, and nothing the server does not serve
    state = (("snapshot", ";".join(snapshot.key)),)
    key = (STATIONS, str(root), owner.id, state, _instance_key(instance))

    def build() -> _Layer | None:
        keep = None if instance is None else instance.keeps
        try:
            catalogs = _catalogs(root, owner.id, None, keep)
        except ObserwatorError:
            return None  # no station of the catalog is kept
        (catalog,) = catalogs
        names = dict.fromkeys(
            name for station in catalog.stations for name in station.properties
        )
        others = sorted(name for name in names if name not in _STATION_COLUMNS)
        features = []
        for station in catalog.stations:
            properties: dict[str, object] = {
                name: _flat(station.properties.get(name)) for name in _STATION_COLUMNS
            }
            properties["provider"] = owner.id
            properties.update(
                (name, _flat(station.properties.get(name))) for name in others
            )
            properties.update(flat_fields(names, station.properties))
            code = station.station_code
            series, profiles = snapshot.datasets_of(code), snapshot.profiles_of(code)
            properties["datasets"] = ";".join(item["dataset"] for item in series)
            properties["profiles"] = ";".join(item["dataset"] for item in profiles)
            years = record_years([*series, *profiles])
            for name, year in years.items():
                properties[f"{name}_year"] = None if year is None else int(year)
            features.append(
                {
                    "type": "Feature",
                    "id": station.station_code,
                    "geometry": None
                    if station.geometry is None
                    else {"type": "Point", "coordinates": list(station.geometry)},
                    "properties": properties,
                }
            )
        return _Layer(
            tuple(features),
            {str(feature["id"]): place for place, feature in enumerate(features)},
            _bbox(features),
            catalog.lines,
            state,
        )

    return _layer(key, build)


def station_layers(
    root: Path | None, instance: Instance | None, snapshot: Snapshot | None
) -> tuple[_Layer, ...]:
    """
    The station collection of each provider served that has a current catalog kept.

    Parameters
    ----------
    root : Path or None
        The server's data root (`data_root`); None: none.
    instance : Instance or None
        The instance the server applies.
    snapshot : Snapshot or None
        What the server keeps of that root; None without it.
    """
    if root is None or snapshot is None:
        return ()
    return tuple(
        layer
        for owner in providers()
        if _serves(instance, owner.id)
        and (layer := _stations(root, owner, instance, snapshot)) is not None
    )


def _latest_kinds(
    owner: ProviderDescriptor, instance: Instance | None
) -> tuple[str, ...]:
    """The kinds of a provider's ``latest-*`` collections (`_current.served_pairs`)."""
    return tuple(
        kind
        for provider, kind in _current.served_pairs(instance)
        if provider == owner.id
    )


def _iso(moment: datetime) -> str:
    """An instant in UTC, ISO 8601 with ``Z``."""
    aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
    return aware.astimezone(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class _States:
    """Water states by station, and when they were read; None: the map did not answer."""

    of: Mapping[str, str | None]
    fetched_at: datetime | None
    remaining: float


def _water_states(live: LiveCache) -> _States:
    """
    The states of ``current hydro-states``; without the map the readings stand alone.

    Its first reading that outlasts the server's wait is told as that of the readings is:
    the client asks again (`obserwator.api.public.FIRST_WAIT_S`).
    """
    try:
        given = live.answer("current hydro-states", {})
    except ObserwatorError as exc:
        if exc.details.get("reason") == "reading":
            raise
        return _States({}, None, CURRENT_RETRY_S)
    states = cast("tuple[HydroState, ...]", given.value.result)
    return _States(
        {state.station_code: state.water_state for state in states},
        given.fetched_at,
        given.remaining,
    )


def _latest(
    stations: _Layer,
    owner: ProviderDescriptor,
    kind: str,
    fresh: Provided[CommandResult[object]],
    states: _States | None,
    instance: Instance | None,
) -> _Layer:
    """The latest readings of a provider's stations of one kind, at their points."""
    read = (fresh.fetched_at, None if states is None else states.fetched_at)
    key = (
        LATEST,
        owner.id,
        kind,
        stations.inputs,
        read,
        states is not None,
        _instance_key(instance),
    )

    def build() -> _Layer:
        reading = cast(CurrentReading, fresh.value.result)
        located = {
            feature["id"]: feature
            for feature in stations.features
            if feature["geometry"] is not None
            and feature["properties"].get("kind") == kind
        }
        rows: dict[str, list[CurrentRow]] = {}
        for each in reading.rows:
            rows.setdefault(each.station, []).append(each)
        variables = _current.variables(owner.id, kind)
        # One schema per collection: a river only where the catalog knows any
        rivers = any(each["properties"].get("river") for each in located.values())
        classed = _current.has_precipitation_class(owner.id, kind)
        # A sum names its period; one schema per collection: every feature has its field.
        summed = {each.variable for each in reading.rows if each.period is not None}
        features = []
        for code, found in rows.items():
            station = located.get(code)
            if station is None:
                continue  # not in the catalog, or without a point, or not kept
            by_variable = {each.variable: each for each in found}
            properties: dict[str, object] = {
                "station_code": code,
                "name": station["properties"].get("name"),
                "provider": owner.id,
                "kind": kind,
            }
            if rivers:
                properties["river"] = station["properties"].get("river")
            for variable in variables:
                row = by_variable.get(variable)
                properties[variable] = None if row is None else row.value
                properties[f"{variable}_unit"] = None if row is None else row.unit
                properties[f"{variable}_time"] = None if row is None else _iso(row.time)
                if variable in summed:
                    properties[f"{variable}_period"] = (
                        None if row is None else row.period
                    )
            if states is not None:
                properties["water_state"] = states.of.get(code)
                properties["water_state_fetched_at"] = (
                    None if states.fetched_at is None else iso_utc(states.fetched_at)
                )
            if classed:
                properties["precipitation_class"] = _current.precipitation_class(
                    by_variable.get("P"), fresh.fetched_at
                )
            properties["tier"] = ";".join(dict.fromkeys(each.tier for each in found))
            properties["fetched_at"] = iso_utc(fresh.fetched_at)
            features.append(
                {
                    "type": "Feature",
                    "id": code,
                    "geometry": station["geometry"],
                    "properties": properties,
                }
            )
        lines = Attribution(reading.attribution, reading.terms_notice)
        if states is not None:
            lines |= attribution("imgw_hydro")
        lines |= stations.lines
        return _Layer(
            tuple(features),
            {str(feature["id"]): place for place, feature in enumerate(features)},
            _bbox(features),
            lines,
            (stations.inputs, read),
        )

    made = _layer(key, build)
    assert made is not None
    return made


# --------------------------------------------------------------------------
# Collections
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Collection:
    """A collection the server serves: its id, provider, kind and station features."""

    id: str
    owner: ProviderDescriptor
    kind: str | None
    stations: _Layer

    @property
    def latest(self) -> bool:
        return self.kind is not None

    def metadata_lines(self) -> Attribution:
        """The lines of its metadata: of a ``latest-*`` its sources' first, the catalog's."""
        if self.kind is None:
            return self.stations.lines
        return _current.lines(self.owner.id, self.kind) | self.stations.lines

    def bbox(self) -> tuple[float, float, float, float] | None:
        """The extent of its points: a ``latest-*`` one's, of the catalog's of its kind."""
        if self.kind is None:
            return self.stations.bbox
        return _bbox(
            f
            for f in self.stations.features
            if f["properties"].get("kind") == self.kind
        )


def _identifier(owner: ProviderDescriptor, kind: str | None) -> str:
    acronym = owner.id.lower()
    return f"{STATIONS}-{acronym}" if kind is None else f"{LATEST}-{acronym}-{kind}"


def _collections(
    root: Path | None, instance: Instance | None, computing: Computing
) -> list[_Collection]:
    """Every collection served, in the registry's order, each provider's stations first."""
    found: list[_Collection] = []
    if root is None:
        return found
    snapshot = computing.snapshot(root)
    for owner in providers():
        if not _serves(instance, owner.id):
            continue
        stations = _stations(root, owner, instance, snapshot)
        if stations is None:
            continue
        found.append(_Collection(_identifier(owner, None), owner, None, stations))
        found.extend(
            _Collection(_identifier(owner, kind), owner, kind, stations)
            for kind in _latest_kinds(owner, instance)
        )
    return found


def _collection(collection_id: str, computing: Computing) -> _Collection:
    """The collection of an id, read for its provider only; ``not_found`` without one."""
    root, instance = data_root(), served_instance()
    prefix, _, rest = collection_id.partition("-")
    acronym, _, kind = rest.partition("-") if prefix == LATEST else (rest, "", "")
    for owner in providers():
        if owner.id.lower() != acronym or root is None:
            continue
        if not _serves(instance, owner.id):
            break
        if prefix == LATEST and kind not in _latest_kinds(owner, instance):
            break
        if prefix not in (STATIONS, LATEST):
            break
        stations = _stations(root, owner, instance, computing.snapshot(root))
        if stations is None:
            break
        return _Collection(collection_id, owner, kind or None, stations)
    raise ObserwatorError(
        message("ogcapi.no_collection", collection=collection_id[:100]),
        code="not_found",
        details={"option": "collectionId", "value": collection_id[:100]},
        hint=message("ogcapi.hint_collections"),
    )


def _kind_word(kind: str, lang: Lang) -> str:
    words = {
        "hydro": message("ogcapi.kind_hydro", lang=lang),
        "meteo": message("ogcapi.kind_meteo", lang=lang),
        "groundwater": message("ogcapi.kind_groundwater", lang=lang),
    }
    return str(words.get(kind, kind))


def _description(collection: _Collection, lang: Lang) -> str:
    """Its text, then its lines, one a line: QGIS's abstract of the layer."""
    name = collection.owner.short_name
    if collection.kind is None:
        texts = [message("ogcapi.stations_description", lang=lang, provider=name)]
    else:
        texts = [
            message(
                "ogcapi.latest_description",
                lang=lang,
                provider=name,
                kind=_kind_word(collection.kind, lang),
            )
        ]
        pair = (collection.owner.id, collection.kind)
        if _current.water_states(*pair) is not None:
            texts.append(message("ogcapi.latest_states", lang=lang))
        if _current.has_precipitation_class(*pair):
            texts.append(message("ogcapi.latest_precipitation", lang=lang))
    text = " ".join(texts)
    lines = collection.metadata_lines()
    return "\n\n".join((text, "\n".join(lines.lines))) if lines else text


def _title(collection: _Collection, lang: Lang) -> str:
    name = collection.owner.short_name
    if collection.kind is None:
        return str(message("ogcapi.stations_title", lang=lang, provider=name))
    return str(
        message(
            "ogcapi.latest_title",
            lang=lang,
            provider=name,
            kind=_kind_word(collection.kind, lang),
        )
    )


def _link(href: str, rel: str, kind: str, title: str | None = None) -> dict[str, str]:
    link = {"href": href, "rel": rel, "type": kind}
    if title is not None:
        link["title"] = title
    return link


def _base(request: Request) -> str:
    """The absolute address of the API's root, ``…/ogcapi``, without a closing slash."""
    return link_to(request, "/ogcapi")


def _metadata(collection: _Collection, base: str, lang: Lang) -> dict[str, Any]:
    """The description of a collection, as ``collections`` and its own path give it."""
    href = f"{base}/collections/{collection.id}"
    license_ = collection.owner.license
    links = [
        _link(href, "self", JSON),
        _link(f"{href}/items", "items", GEOJSON),
        _link(f"{href}/queryables", QUERYABLES, SCHEMA),
        _link(license_.url, "license", "text/html", license_.id),
    ]
    if license_.terms_url:
        links.append(_link(license_.terms_url, "license", "text/html"))
    document: dict[str, Any] = {
        "id": collection.id,
        "title": _title(collection, lang),
        "description": _description(collection, lang),
        "links": links,
        "itemType": "feature",
        "crs": [CRS84],
    }
    bbox = collection.bbox()
    if bbox is not None:
        document["extent"] = {"spatial": {"bbox": [list(bbox)], "crs": CRS84}}
    return document


# --------------------------------------------------------------------------
# Parameters
# --------------------------------------------------------------------------


def _invalid(text: str, name: str, value: object = None) -> ObserwatorValidationError:
    """``validation_error`` of a parameter's value (Req. 9): ``details.option`` names it."""
    details: dict[str, object] = {"option": name}
    if value is not None:
        details["value"] = value
    return ObserwatorValidationError(text, details=details)


def _only(request: Request, allowed: Sequence[str]) -> dict[str, str]:
    """The query's parameters, each once and each one the definition names (Req. 8, 9)."""
    found: dict[str, str] = {}
    for name, value in request.query_params.multi_items():
        if name not in allowed:
            raise ObserwatorValidationError(
                message(
                    "ogcapi.unknown_parameter",
                    name=name[:100],
                    allowed=", ".join(allowed) or message("common.none"),
                ),
                details={"option": name[:100], "allowed": list(allowed)},
            )
        if name in found:
            raise ObserwatorValidationError(
                message("api.parameter_given_more_than_once", name=name),
                details={"option": name},
            )
        found[name] = value
    if found.get("f", "json") != "json":
        raise _invalid(message("ogcapi.bad_format", value=found["f"][:100]), "f")
    return found


def _whole_number(given: Mapping[str, str], name: str, low: int) -> int | None:
    text = given.get(name)
    if text is None:
        return None
    try:
        number = int(text.strip())
    except ValueError:
        number = low - 1
    if number < low:
        key = "ogcapi.bad_limit" if name == "limit" else "ogcapi.bad_offset"
        raise _invalid(message(key, value=text[:100]), name, text[:100])
    return number


def _kind(given: Mapping[str, str]) -> str | None:
    """``kind``: one of the station families; one a collection lacks matches nothing."""
    kind = given.get("kind")
    if kind is not None and kind not in KINDS:
        raise _invalid(
            message("ogcapi.bad_kind", value=kind[:100], allowed=", ".join(KINDS)),
            "kind",
            kind[:100],
        )
    return kind


def _box(given: Mapping[str, str]) -> tuple[float, float, float, float] | None:
    """``bbox``: 4 or 6 numbers in CRS84, the heights of 6 left out (Req. 23, 24)."""
    text = given.get("bbox")
    if text is None:
        return None
    try:
        numbers = [float(part) for part in text.split(",")]
    except ValueError:
        numbers = []
    if len(numbers) == 6:
        numbers = [numbers[0], numbers[1], numbers[3], numbers[4]]
    if len(numbers) == 4:
        west, south, east, north = numbers
        if (
            all(-180.0 <= x <= 180.0 for x in (west, east))
            and all(-90.0 <= y <= 90.0 for y in (south, north))
            and south <= north
        ):
            return west, south, east, north
    raise _invalid(message("ogcapi.bad_bbox", value=text[:200]), "bbox", text[:200])


def _instant(text: str) -> bool:
    if not _DATE_TIME.fullmatch(text):
        return False
    try:
        datetime.fromisoformat(text.upper())
    except ValueError:
        return False
    return True


def _check_datetime(given: Mapping[str, str]) -> None:
    """``datetime``: an RFC 3339 date-time or an interval, an end open (Req. 25, 26)."""
    text = given.get("datetime")
    if text is None:
        return
    ends = text.split("/")
    if len(ends) == 1 and _instant(text):
        return
    if len(ends) == 2:
        open_ends = [end in ("", "..") for end in ends]
        if not all(open_ends) and all(
            is_open or _instant(end)
            for end, is_open in zip(ends, open_ends, strict=True)
        ):
            return
    raise _invalid(
        message("ogcapi.bad_datetime", value=text[:100]), "datetime", text[:100]
    )


def _inside(feature: Mapping[str, Any], box: tuple[float, float, float, float]) -> bool:
    """Whether a feature lies in a box; one without a location does (Req. 24 C)."""
    geometry = feature["geometry"]
    if geometry is None:
        return True
    longitude, latitude = geometry["coordinates"][:2]
    west, south, east, north = box
    if not south <= latitude <= north:
        return False
    if west <= east:
        return bool(west <= longitude <= east)
    return bool(longitude >= west or longitude <= east)  # across the antimeridian


# --------------------------------------------------------------------------
# Answers
# --------------------------------------------------------------------------


def _answer(
    request: Request,
    document: Mapping[str, Any],
    caching: Caching,
    *,
    lang: Lang,
    media_type: str = JSON,
    lines: Attribution | None = None,
) -> Response:
    response = JSONResponse(document, media_type=media_type)
    response.headers["Content-Language"] = lang
    return cached(
        request,
        response,
        caching,
        attribution=None if lines is None else lines.attribution,
        terms_notice=None if lines is None else lines.terms_notice,
    )


def _lang(request: Request) -> Lang:
    return accept_language(request.headers.get("accept-language"))


def _features(request: Request, collection: _Collection) -> tuple[_Layer, Caching]:
    """A collection's features and the caching of an answer made from them."""
    key = _instance_key(served_instance())
    if collection.kind is None:
        layer = collection.stations
        # The years and datasets of a feature are those of the current series
        return layer, Caching("current_series", (key, layer.inputs))
    live: LiveCache = request.app.state.live
    fresh = live.answer(
        _current.COMMAND, {"provider": collection.owner.id, "kind": collection.kind}
    )
    states = None
    if _current.water_states(collection.owner.id, collection.kind) is not None:
        states = _water_states(live)
    layer = _latest(
        collection.stations,
        collection.owner,
        collection.kind,
        fresh,
        states,
        served_instance(),
    )
    left = fresh.remaining if states is None else min(fresh.remaining, states.remaining)
    return layer, Caching("current_data", (key, layer.inputs), int(left))


@router.api_route("", methods=["GET", "HEAD"])
def without_slash(request: Request) -> Response:
    """The landing page's address without its slash: ``307``, relative (AGI-6.9)."""
    query = f"?{request.url.query}" if request.url.query else ""
    return Response(status_code=307, headers={"Location": f"ogcapi/{query}"})


@router.api_route("/", methods=["GET", "HEAD"])
def landing(request: Request) -> Response:
    """The landing page: links to the definition, the conformance and the collections."""
    _only(request, ("f",))
    lang = _lang(request)
    base = _base(request)
    instance = served_instance()
    title = instance.title if instance is not None and instance.title else "Obserwator"
    document = {
        "title": title,
        "description": str(message("ogcapi.landing_description", lang=lang)),
        "links": [
            _link(f"{base}/", "self", JSON),
            _link(f"{base}/api", "service-desc", OPENAPI),
            _link(f"{base}/conformance", "conformance", JSON),
            _link(f"{base}/collections", "data", JSON),
        ],
    }
    return _answer(
        request, document, Caching("catalog", (_instance_key(instance),)), lang=lang
    )


@router.api_route("/conformance", methods=["GET", "HEAD"])
def conformance(request: Request) -> Response:
    """The conformance classes the API meets."""
    _only(request, ("f",))
    return _answer(
        request, {"conformsTo": list(CONFORMANCE)}, Caching("catalog"), lang="en"
    )


@router.api_route("/api", methods=["GET", "HEAD"])
def definition(request: Request) -> Response:
    """The API's definition in OpenAPI 3.0 (English, AGI-9.2)."""
    _only(request, ("f",))
    instance = served_instance()
    found = _collections(data_root(), instance, request.app.state.computing)
    stations = [collection.id for collection in found if collection.kind is None]
    return _answer(
        request,
        openapi(_base(request), stations),
        Caching("catalog", (_instance_key(instance), tuple(stations))),
        lang="en",
        media_type=OPENAPI,
    )


@router.api_route("/collections", methods=["GET", "HEAD"])
def collections(request: Request) -> Response:
    """Every collection served, with its description, links and extent."""
    _only(request, ("f",))
    lang = _lang(request)
    base = _base(request)
    instance = served_instance()
    found = _collections(data_root(), instance, request.app.state.computing)
    document = {
        "links": [_link(f"{base}/collections", "self", JSON)],
        "collections": [_metadata(collection, base, lang) for collection in found],
    }
    inputs = tuple(collection.stations.inputs for collection in found)
    return _answer(
        request,
        document,
        Caching("catalog", (_instance_key(instance), inputs)),
        lang=lang,
    )


@router.api_route("/collections/{collection_id}", methods=["GET", "HEAD"])
def collection(request: Request, collection_id: str) -> Response:
    """One collection, as ``collections`` describes it."""
    _only(request, ("f",))
    lang = _lang(request)
    found = _collection(collection_id, request.app.state.computing)
    document = _metadata(found, _base(request), lang)
    key = _instance_key(served_instance())
    return _answer(
        request, document, Caching("catalog", (key, found.stations.inputs)), lang=lang
    )


@router.api_route("/collections/{collection_id}/queryables", methods=["GET", "HEAD"])
def queryables(request: Request, collection_id: str) -> Response:
    """The properties ``items`` filters by, as a JSON Schema (Part 3): ``kind``."""
    _only(request, ("f",))
    lang = _lang(request)
    found = _collection(collection_id, request.app.state.computing)
    document = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"{_base(request)}/collections/{found.id}/queryables",
        "type": "object",
        "title": _title(found, lang),
        "properties": {"kind": _KIND_SCHEMA},
        "additionalProperties": False,
    }
    return _answer(request, document, Caching("catalog"), lang=lang, media_type=SCHEMA)


@router.api_route("/collections/{collection_id}/items", methods=["GET", "HEAD"])
def items(request: Request, collection_id: str) -> Response:
    """A page of a collection's features, with their lines (DEV-20.5)."""
    given = _only(request, _ITEMS)
    limit = min(_whole_number(given, "limit", 1) or DEFAULT_LIMIT, MAX_LIMIT)
    offset = _whole_number(given, "offset", 0) or 0
    box = _box(given)
    kind = _kind(given)
    _check_datetime(given)
    found = _collection(collection_id, request.app.state.computing)
    layer, caching = _features(request, found)
    matched = [
        f
        for f in layer.features
        if (kind is None or f["properties"].get("kind") == kind)
        and (box is None or _inside(f, box))
    ]
    page = matched[offset : offset + limit]
    href = f"{_base(request)}/collections/{found.id}"
    this = URL(f"{href}/items").replace(query=request.url.query)
    links = [
        _link(str(this), "self", GEOJSON),
        _link(href, "collection", JSON),
        _link(f"{href}/queryables", QUERYABLES, SCHEMA),
    ]
    if offset + limit < len(matched):
        following = this.include_query_params(offset=offset + limit)
        links.append(_link(str(following), "next", GEOJSON))
    document: dict[str, Any] = {
        "type": "FeatureCollection",
        "features": page,
        "numberMatched": len(matched),
        "numberReturned": len(page),
        "links": links,
        **layer.lines.fields(),
    }
    response = _answer(
        request,
        document,
        caching,
        lang=_lang(request),
        media_type=GEOJSON,
        lines=layer.lines,
    )
    # In a header too, where Part 3's conformance test looks for it
    response.headers["Link"] = f'<{href}/queryables>; rel="{QUERYABLES}"'
    return response


@router.api_route(
    "/collections/{collection_id}/items/{feature_id}", methods=["GET", "HEAD"]
)
def feature(request: Request, collection_id: str, feature_id: str) -> Response:
    """One feature of a collection, by its ``id``, with its lines."""
    _only(request, ("f",))
    found = _collection(collection_id, request.app.state.computing)
    layer, caching = _features(request, found)
    place = layer.ids.get(feature_id)
    if place is None:
        raise ObserwatorError(
            message("ogcapi.no_feature", feature=feature_id[:100], collection=found.id),
            code="not_found",
            details={"option": "featureId", "value": feature_id[:100]},
            hint=message("ogcapi.hint_features", collection=found.id),
        )
    href = f"{_base(request)}/collections/{found.id}"
    document = {
        **layer.features[place],
        "links": [
            _link(f"{href}/items/{feature_id}", "self", GEOJSON),
            _link(href, "collection", JSON),
        ],
        **layer.lines.fields(),
    }
    return _answer(
        request,
        document,
        caching,
        lang=_lang(request),
        media_type=GEOJSON,
        lines=layer.lines,
    )


# --------------------------------------------------------------------------
# The definition: OpenAPI 3.0
# --------------------------------------------------------------------------


def _ok(description: str, media: str, schema: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {media: {"schema": {"$ref": f"#/components/schemas/{schema}"}}},
    }


_ERRORS = {
    "304": {
        "description": "Not modified: the client's copy is current (If-None-Match)"
    },
    "400": {"$ref": "#/components/responses/Problem"},
    "404": {"$ref": "#/components/responses/Problem"},
    "429": {"$ref": "#/components/responses/Problem"},
    "500": {"$ref": "#/components/responses/Problem"},
    "502": {"$ref": "#/components/responses/Problem"},
    "503": {"$ref": "#/components/responses/Problem"},
}


def _operation(
    operation_id: str,
    summary: str,
    ok: dict[str, Any],
    parameters: Sequence[str] = (),
) -> dict[str, Any]:
    return {
        "get": {
            "operationId": operation_id,
            "summary": summary,
            "parameters": [
                {"$ref": f"#/components/parameters/{name}"}
                for name in (*parameters, "f")
            ],
            "responses": {"200": ok, **_ERRORS},
        }
    }


def openapi(base: str, stations: Sequence[str] = ()) -> dict[str, Any]:
    """
    The API's definition: OpenAPI 3.0.3 of every path and parameter it serves.

    Parameters
    ----------
    base : str
        The absolute address of the API's root, ``…/ogcapi``: its ``servers``.
    stations : sequence of str, optional
        The ``stations-*`` collections served, each with a path of its own for ``items``:
        QGIS sends a layer's filter ``"kind" = 'hydro'`` to the server only when the
        definition names ``kind`` at the collection's own path.

    Returns
    -------
    dict
        The definition; its schemas are those of Part 1 (``landingPage``,
        ``confClasses``, ``collections``, ``collection``, ``featureCollectionGeoJSON``,
        ``featureGeoJSON``), written out, and a problem document of every error.
    """
    link = {
        "type": "object",
        "required": ["href", "rel"],
        "properties": {
            "href": {"type": "string"},
            "rel": {"type": "string"},
            "type": {"type": "string"},
            "title": {"type": "string"},
        },
    }
    links = {"type": "array", "items": {"$ref": "#/components/schemas/link"}}
    lines = {"type": "array", "items": {"type": "string"}}
    geometry = {
        "nullable": True,
        "type": "object",
        "required": ["type", "coordinates"],
        "properties": {
            "type": {"type": "string", "enum": ["Point"]},
            "coordinates": {
                "type": "array",
                "minItems": 2,
                "maxItems": 2,
                "items": {"type": "number"},
            },
        },
    }
    feature = {
        "type": "object",
        "required": ["type", "geometry", "properties"],
        "properties": {
            "type": {"type": "string", "enum": ["Feature"]},
            "id": {"type": "string"},
            "geometry": geometry,
            "properties": {"type": "object", "nullable": True},
            "links": links,
            "attribution": lines,
            "terms_notice": lines,
        },
    }
    items = _operation(
        "getFeatures",
        "A page of a collection's features",
        _ok(
            "The features of the page, with their lines",
            GEOJSON,
            "featureCollectionGeoJSON",
        ),
        ("collectionId", "limit", "offset", "bbox", "datetime", "kind"),
    )
    own = {
        f"/collections/{name}/items": _operation(
            f"getFeatures_{name.replace('-', '_')}",
            f"A page of the features of {name}",
            items["get"]["responses"]["200"],
            ("limit", "offset", "bbox", "datetime", "kind"),
        )
        for name in stations
    }
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "Obserwator: OGC API – Features",
            "version": _version.__version__,
            "description": "The stations of the data providers an Obserwator server "
            "serves and their latest readings, as OGC API – Features, Part 1: Core, "
            "GeoJSON and OpenAPI 3.0, and the queryables of Part 3, every coordinate in CRS84. Each collection's "
            "description carries its provider's attribution and terms lines, and every "
            "answer of features carries them as attribution and terms_notice.",
            "license": {"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
        },
        "servers": [{"url": base}],
        "paths": {
            "/": _operation(
                "getLandingPage",
                "The landing page",
                _ok(
                    "The links to the definition, the conformance and the data",
                    JSON,
                    "landingPage",
                ),
            ),
            "/conformance": _operation(
                "getConformanceDeclaration",
                "The conformance classes",
                _ok("The conformance classes the API meets", JSON, "confClasses"),
            ),
            "/api": _operation(
                "getApiDefinition",
                "This definition",
                {
                    "description": "The definition in OpenAPI 3.0",
                    "content": {OPENAPI: {"schema": {"type": "object"}}},
                },
            ),
            "/collections": _operation(
                "getCollections",
                "The collections",
                _ok("Every collection the server serves", JSON, "collections"),
            ),
            "/collections/{collectionId}": _operation(
                "describeCollection",
                "One collection",
                _ok("The collection's description", JSON, "collection"),
                ("collectionId",),
            ),
            "/collections/{collectionId}/queryables": _operation(
                "getQueryables",
                "The properties items filters by",
                {
                    "description": "A JSON Schema of the queryables",
                    "content": {SCHEMA: {"schema": {"type": "object"}}},
                },
                ("collectionId",),
            ),
            "/collections/{collectionId}/items": items,
            **own,
            "/collections/{collectionId}/items/{featureId}": _operation(
                "getFeature",
                "One feature",
                _ok("The feature, with its lines", GEOJSON, "featureGeoJSON"),
                ("collectionId", "featureId"),
            ),
        },
        "components": {
            "parameters": {
                "collectionId": {
                    "name": "collectionId",
                    "in": "path",
                    "required": True,
                    "description": "stations-<provider> or latest-<provider>-<kind>",
                    "schema": {"type": "string"},
                },
                "featureId": {
                    "name": "featureId",
                    "in": "path",
                    "required": True,
                    "description": "The station's code",
                    "schema": {"type": "string"},
                },
                "limit": {
                    "name": "limit",
                    "in": "query",
                    "required": False,
                    "description": "The most features of a page; a larger value is "
                    "the maximum",
                    "schema": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_LIMIT,
                        "default": DEFAULT_LIMIT,
                    },
                    "style": "form",
                    "explode": False,
                },
                "offset": {
                    "name": "offset",
                    "in": "query",
                    "required": False,
                    "description": "The features matched before the page's first "
                    "(the next links)",
                    "schema": {"type": "integer", "minimum": 0, "default": 0},
                    "style": "form",
                    "explode": False,
                },
                "bbox": {
                    "name": "bbox",
                    "in": "query",
                    "required": False,
                    "description": "West, south, east, north in CRS84 (six numbers: "
                    "with heights, left out); a feature without a location matches",
                    "schema": {
                        "type": "array",
                        "minItems": 4,
                        "maxItems": 6,
                        "items": {"type": "number"},
                    },
                    "style": "form",
                    "explode": False,
                },
                "datetime": {
                    "name": "datetime",
                    "in": "query",
                    "required": False,
                    "description": "An RFC 3339 date-time or interval; no feature has "
                    "a temporal geometry, so every feature matches",
                    "schema": {"type": "string"},
                    "style": "form",
                    "explode": False,
                },
                "kind": {
                    "name": "kind",
                    "in": "query",
                    "required": False,
                    "description": "Only the features of this kind (the queryable "
                    "kind); one the collection does not hold matches nothing",
                    "schema": _KIND_SCHEMA,
                    "style": "form",
                    "explode": False,
                },
                "f": {
                    "name": "f",
                    "in": "query",
                    "required": False,
                    "description": "The encoding: JSON (GeoJSON of features) only",
                    "schema": {"type": "string", "enum": ["json"]},
                    "style": "form",
                    "explode": False,
                },
            },
            "responses": {
                "Problem": {
                    "description": "An error: RFC 9457 problem document, never kept "
                    "by a cache (no-store); 429 with Retry-After",
                    "content": {
                        "application/problem+json": {
                            "schema": {"$ref": "#/components/schemas/exception"}
                        }
                    },
                }
            },
            "schemas": {
                "link": link,
                "landingPage": {
                    "type": "object",
                    "required": ["links"],
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "links": links,
                    },
                },
                "confClasses": {
                    "type": "object",
                    "required": ["conformsTo"],
                    "properties": {
                        "conformsTo": {"type": "array", "items": {"type": "string"}}
                    },
                },
                "extent": {
                    "type": "object",
                    "properties": {
                        "spatial": {
                            "type": "object",
                            "properties": {
                                "bbox": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "type": "array",
                                        "minItems": 4,
                                        "maxItems": 4,
                                        "items": {"type": "number"},
                                    },
                                },
                                "crs": {"type": "string", "enum": [CRS84]},
                            },
                        }
                    },
                },
                "collection": {
                    "type": "object",
                    "required": ["id", "links"],
                    "properties": {
                        "id": {"type": "string"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "links": links,
                        "extent": {"$ref": "#/components/schemas/extent"},
                        "itemType": {"type": "string"},
                        "crs": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "collections": {
                    "type": "object",
                    "required": ["links", "collections"],
                    "properties": {
                        "links": links,
                        "collections": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/collection"},
                        },
                    },
                },
                "featureGeoJSON": feature,
                "featureCollectionGeoJSON": {
                    "type": "object",
                    "required": ["type", "features"],
                    "properties": {
                        "type": {"type": "string", "enum": ["FeatureCollection"]},
                        "features": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/featureGeoJSON"},
                        },
                        "links": links,
                        "numberMatched": {"type": "integer", "minimum": 0},
                        "numberReturned": {"type": "integer", "minimum": 0},
                        "attribution": lines,
                        "terms_notice": lines,
                    },
                },
                "exception": {
                    "type": "object",
                    "required": ["code", "title", "status", "detail"],
                    "properties": {
                        "type": {"type": "string"},
                        "code": {"type": "string"},
                        "title": {"type": "string"},
                        "status": {"type": "integer"},
                        "detail": {"type": "string"},
                        "details": {"type": "object"},
                    },
                },
            },
        },
    }
