"""
Obserwator's data root as the GUI reads it: catalogs, series, stored analyses, catchments.

The GUI never writes under the root (ADR-013 D5). It reads it only through the public
readers of `obserwator.store` (`read_catalog`, `read_series_index`, `read_series`,
`current_version`, `series_months`, `export_stations`) and asks again at most once a
minute whether a current version changed, so a new ``series build``, catalog or
``analyses build`` shows without a restart; that read runs in the background, the
requests taking the last snapshot meanwhile. In memory: the station layer of the
current versions, what the GUI shows of each series index (its ranges without a value
counted, not kept), the most recent series documents (at most 32 and 2 million cells)
and the 4 most recent files of the stations. An hourly series (ADR-031) is held as the
current version of each of its months, one series to the GUI; the chart of „teraz”
reads a station's months from the first of its range on (ADR-030's step O6), a document of its own.
Of Copernicus Marine's profiles (ADR-047) the GUI keeps what each month's index
(``profiles.json``) says of each station, its variables, depths and hours, and reads
no profile: it names them and draws none.
The current CAMELS-PL catchments (ADR-037) are read once per version and IMGW-PIB
catalog through `list_catchments` and `read_catchments_index` (`ServedCatchments`).
The catalog of a provider that joins another's stations (`ProviderAdapter.joins`:
CAMELS-PL's attributes of IMGW-PIB's gauges, ADR-036) draws no station of its own: its
nested groups (``camels``) join the properties of the station of the same code.
"""

from __future__ import annotations

import contextlib
import gc
import hashlib
import importlib
import json
import pickle
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal, NamedTuple

from obserwator.captures import publication
from obserwator.datasets import (
    Kind,
    builds_profiles,
    builds_series,
    catalog_name,
    datasets,
    get_dataset,
    get_provider,
    monthly_series,
    providers,
)
from obserwator.exceptions import ObserwatorDataError, ObserwatorError
from obserwator.gui._catchments import ServedCatchments, read_served
from obserwator.gui._http import etag_of
from obserwator.instance import Instance
from obserwator.messages import message
from obserwator.models import NormalizedRecord
from obserwator.store import (
    StationFeature,
    StationSeriesIndex,
    StoreEntry,
    analysis_definitions,
    current_version,
    export_stations,
    read_catalog,
    read_series,
    read_series_index,
    series_months,
)
from obserwator.store.reader import (
    CATCHMENTS_PROVIDER,
    CATCHMENTS_SLOT,
    PROFILES_DIR,
    PROFILES_SCHEMA,
)

RELOAD_AFTER_S = 60.0
"""How long the current versions are trusted before the root is asked again [s]."""
SERIES_DOCUMENTS = 32
"""How many station series documents stay in memory at most."""
SERIES_CELLS = 2_000_000
"""How many cells (`series_cells`) the station series documents in memory hold at most,
30 to 60 bytes each: a synoptic station's whole series (37 variables over 60 years) is
1.2 million cells, a hydrological station's 0.1 million. The most recent document stays
even when it alone is larger."""
STATIONS_FILES = 4
"""How many files of the stations stay in memory (one is a few MB on a full root)."""
StationsFormat = Literal["geojson", "csv"]
"""The formats of `export_stations`."""
CATALOG_SLOTS: Mapping[str, str] = {
    provider.id: f"catalog:{provider.key_prefix}.{catalog_name(provider.id)}"
    for provider in providers()
}
"""The catalog of each provider, as `current_version` names it (CAMELS-PL's attributes)."""
ANALYSES_SLOTS: Mapping[str, str] = {
    provider.id: f"analyses:{provider.key_prefix}.analyses"
    for provider in providers()
    if provider.adapter.joins is None
    and {definition.kind for definition in analysis_definitions()}
    & set(provider.adapter.kinds)
}
"""The stored analyses of each provider whose stations an analysis applies to (ADR-016:
hydrological and meteorological ones), as `current_version` names them; none of a
provider of groundwater objects alone (PIG-PIB, ADR-035), which no analysis applies to,
and none of a provider that joins another's stations (CAMELS-PL, ADR-036): its stations
are the other provider's, whose analyses they get."""
_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
"""The directory of a month of a profile dataset (``YYYY-MM``, ADR-047)."""


def in_thread(job: Callable[[], None]) -> None:
    """Run ``job`` in a daemon thread: the re-read of the root behind the requests."""
    threading.Thread(target=job, name="obserwator-gui-root", daemon=True).start()


def series_datasets(e_obs: bool = False) -> tuple[str, ...]:
    """
    The datasets whose station series the GUI serves from a data root, in registry order.

    A series with a publication state (ADR-030 D5) is left out while that state
    is ``private`` (`captures.publication`): a sub-daily series built from a private
    capture and the series of a private source, such as a provider fed by files
    whose tier is not ``verified`` (ADR-033), as every product of a private source is
    left out of the public surfaces; asked on every read of the root, so a change of
    ``[obserwator.capture]`` shows within a minute. A series under the E-OBS data
    policy (`ProviderAdapter.restricted`: CAMELS-PL's E-OBS series and simulations,
    ADR-036) only with ``e_obs`` (`Instance.e_obs`, off by default).
    """
    return tuple(
        descriptor.key
        for descriptor in datasets()
        if builds_series(descriptor)
        and (e_obs or descriptor.key not in _restricted(descriptor.provider))
        and (
            (descriptor.tier == "verified" and descriptor.inputs is None)
            or publication(descriptor.key) == "public"
        )
    )


def profile_datasets() -> tuple[str, ...]:
    """
    The datasets whose profiles the GUI names (ADR-047), in registry order.

    Each dataset of the time unit ``profile`` (`builds_profiles`) left out while its
    publication state is ``private`` (`captures.publication`), as `series_datasets`
    leaves out a series; asked on every read of the root.
    """
    return tuple(
        descriptor.key
        for descriptor in datasets()
        if builds_profiles(descriptor) and publication(descriptor.key) == "public"
    )


def _restricted(provider: str) -> frozenset[str]:
    """The datasets of a provider under the E-OBS data policy (`ProviderAdapter.restricted`)."""
    return get_provider(provider).adapter.restricted


def served_providers(instance: Instance | None) -> tuple[str, ...]:
    """
    The providers whose data the deployment serves, by id.

    Without an instance every one of the registry served by default
    (`ProviderAdapter.served_by_default`: what a deployment serves while no provider
    is off by default, `obserwator.instance.default_instance`), else those it serves
    (`Instance.served`, the featured one first); a provider whose catalog joins
    another's stations (`ProviderAdapter.joins`: CAMELS-PL's gauges are IMGW-PIB's,
    ADR-036) only beside that provider, since its data have no station of their own.
    The GUI draws their stations; the regulamin and the attribution of the session
    name them.
    """
    every = (
        tuple(p.id for p in providers() if p.adapter.served_by_default)
        if instance is None
        else instance.served
    )
    return tuple(
        provider
        for provider in every
        if (host := get_provider(provider).adapter.joins) is None or host in every
    )


def _iso(value: date | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    return value.isoformat()


def _day(value: date | datetime | None) -> str | None:
    """The calendar day of a date or a time, as ``YYYY-MM-DD``."""
    text = _iso(value)
    return text[:10] if text else None


def series_cells(document: Mapping[str, Any]) -> int:
    """
    The size of a series document (`DataRoot.series_document`) in cells.

    Its rows times its columns (the date, the hydrological year, each variable's
    values and, of half-years, the period and each variable's dates of extremes), its
    flags and, of hourly series, each run of a tier (three cells).
    """
    columns = 2 + len(document["values"]) + len(document.get("extremes", ()))
    if "period" in document:
        columns += 1
    flags = sum(len(rows) for rows in document["flags"].values())
    tiers = sum(len(runs) for runs in document.get("tiers", {}).values())
    return len(document["dates"]) * columns + flags + 3 * tiers


@dataclass(frozen=True)
class Version:
    """
    One current version of the root: catalog, series, stored analyses or catchments.

    Attributes
    ----------
    slot : str
        ``catalog:<key>``, ``series:<key>``, ``series:<key>:<YYYY-MM>`` (a month of an
        hourly series, ADR-031), ``analyses:<key>`` or ``catchments:<key>``.
    path : Path
        The version's main file (``stations.geojson``, ``series.json``,
        ``analyses.json``, ``catchments.json``).
    label : str
        The version directory's name, as the panel shows it (``2026-09-21_2a6443c3``);
        of a month, with the month's directory (``2026-10/2026-11-23_2a6443c3``).
    sha256 : str
        SHA-256 of the main file, from its sidecar; of an hourly series, of the
        months' slots and SHA-256 (`read_months`).
    downloaded_at : str or None
        When the version was made, ISO 8601 UTC.
    programs : Mapping of str to list of str
        The versions of each program that computed stored analyses, by tool, as
        their sidecar records them; empty for the other kinds.
    release : str or None
        The CAMELS-PL release the catchments were read from (``2.1.0``), as their
        sidecar records it; None for the other kinds.
    """

    slot: str
    path: Path
    label: str
    sha256: str
    downloaded_at: str | None
    programs: Mapping[str, list[str]] = field(default_factory=dict)
    release: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """The version as the API shows it: label, SHA-256 and date."""
        return {
            "version": self.label,
            "sha256": self.sha256,
            "downloaded_at": self.downloaded_at,
        }


class Coverage(NamedTuple):
    """
    One variable's coverage at a station as the GUI shows it (`StationCoverage`).

    Attributes
    ----------
    unit : str
        The unit of the variable.
    period : str or None
        The half-year period of semi-annual data, None otherwise.
    first, last : str or None
        The first and the last unit with a value, ``YYYY-MM-DD``; of an hourly series
        the hour, ``YYYY-MM-DDTHH:MM:SSZ``.
    with_value, accumulated : int
        The units with a value and those flagged ``accumulated``.
    gaps : int
        How many ranges without a value the index lists between ``first`` and ``last``
        (of an hourly series, those of each month).
    """

    unit: str
    period: str | None
    first: str | None
    last: str | None
    with_value: int
    accumulated: int
    gaps: int


class Held(NamedTuple):
    """
    What the GUI keeps of a station of a series index (`StationSeriesIndex`).

    Attributes
    ----------
    rows : int
        The rows of the station's Parquet file.
    variables : Mapping of str to Coverage
        The coverage of each variable that has a value, by its key (``"Q_min@winter"``).
    """

    rows: int
    variables: Mapping[str, Coverage]


def _held(entry: StationSeriesIndex) -> Held:
    return Held(
        entry.rows,
        {
            name: Coverage(
                coverage.unit,
                coverage.period,
                _iso(coverage.first),
                _iso(coverage.last),
                coverage.with_value,
                coverage.accumulated,
                len(coverage.gaps),
            )
            for name, coverage in entry.variables.items()
            if coverage.first is not None
        },
    )


def _joined(earlier: Held, later: Held) -> Held:
    """A station's coverage of two consecutive months of an hourly series as one."""
    variables = dict(earlier.variables)
    for name, coverage in later.variables.items():
        known = variables.get(name)
        variables[name] = (
            coverage
            if known is None
            else known._replace(
                last=coverage.last,
                with_value=known.with_value + coverage.with_value,
                accumulated=known.accumulated + coverage.accumulated,
                gaps=known.gaps + coverage.gaps,
            )
        )
    return Held(earlier.rows + later.rows, variables)


class Month(NamedTuple):
    """
    The current version of one month of an hourly series (ADR-031).

    Attributes
    ----------
    month : str
        ``YYYY-MM``.
    version : Version
        Its current version (slot ``series:<key>:<YYYY-MM>``).
    stations : frozenset of str
        The stations of its index (a station without a value in the month is left
        out of it).
    """

    month: str
    version: Version
    stations: frozenset[str]


@dataclass(frozen=True)
class Series:
    """
    The current series version of a dataset and what the GUI keeps of its index.

    Attributes
    ----------
    dataset : str
        The dataset.
    version : Version
        Its current series version; of an hourly series one made of its months'
        (`read_months`).
    year_type : str
        ``hydrological`` or ``calendar``: the year numbering of the index.
    stations : Mapping of str to Held
        Every station of the index, its gap ranges counted (`read_held`); of an hourly
        series, of every month.
    months : tuple of Month, optional
        Of an hourly series, the current version of each month, ascending; empty for
        every other series.
    """

    dataset: str
    version: Version
    year_type: str
    stations: Mapping[str, Held]
    months: tuple[Month, ...] = ()


def compact[T](make: Callable[[], T]) -> T:
    """
    What ``make`` returns, made again once everything else it made is gone.

    Python returns an arena (1 MiB) of small objects to the system only when every
    object in it is gone, and its free lists keep some of the objects just freed. What
    a large read keeps (the summary of a 50 MB index, a station's series) is made among
    the read's objects and would keep the arenas of all of them, hundreds of MB that
    then sit unused (in swap, once the system needs the memory). So it is kept as bytes
    while the read's objects go and the free lists are emptied (`gc.collect`), and is
    made again from them, in the memory that is left.

    Parameters
    ----------
    make : callable
        Makes the value: any object `pickle` takes.

    Returns
    -------
    object
        An equal value.
    """
    packed = pickle.dumps(make(), protocol=pickle.HIGHEST_PROTOCOL)
    gc.collect()
    found: T = pickle.loads(packed)
    return found


def read_held(dataset: str, version: Version) -> Series:
    """
    A dataset's current series with what the GUI shows of its index (`Held`).

    The index lists every range without a value of every variable of every station;
    the GUI shows only how many there are. On a full root the ranges are most of the
    index: 1.8 million of the snow variables of the precipitation series, 230 MB in
    memory once read, 600 MB while `read_series_index` reads them; the summary is
    `compact`.

    Parameters
    ----------
    dataset : str
        The dataset.
    version : Version
        Its current series version.

    Returns
    -------
    Series
        The version, the index's year type and its stations.

    Raises
    ------
    ObserwatorError
        When the index cannot be read (`read_series_index`).
    """

    def summary() -> tuple[str, dict[str, Held]]:
        index = read_series_index(version.path)
        return index.year_type, {code: _held(e) for code, e in index.stations.items()}

    year_type, stations = compact(summary)
    return Series(dataset, version, year_type, stations)


def read_months(dataset: str, months: Sequence[Version]) -> Series:
    """
    An hourly series (ADR-031) as one series: the current version of each month.

    Each station's coverage spans its months (`Held`): the first value of its first
    month, the last of its last, the values, flags and gap ranges of every month
    counted. The series' version is the last month's, its label and path; its SHA-256
    is that of every month's slot and SHA-256, so a new version of any month changes
    the ETags.

    Parameters
    ----------
    dataset : str
        A dataset whose series is kept by month (`monthly_series`).
    months : sequence of Version
        The current version of each month, ascending; at least one.

    Returns
    -------
    Series
        The joined version, the year type, every station of any month and the months.

    Raises
    ------
    ObserwatorError
        When the index of a month cannot be read (`read_series_index`).
    """

    def summary() -> tuple[str, dict[str, Held], list[frozenset[str]]]:
        year_type = "calendar"
        stations: dict[str, Held] = {}
        held: list[frozenset[str]] = []
        for version in months:
            index = read_series_index(version.path)
            year_type = index.year_type
            held.append(frozenset(index.stations))
            for code, entry in index.stations.items():
                known = stations.get(code)
                stations[code] = (
                    _held(entry) if known is None else _joined(known, _held(entry))
                )
        return year_type, stations, held

    year_type, stations, held = compact(summary)
    return Series(
        dataset,
        _months_version(f"series:{dataset}", months),
        year_type,
        stations,
        tuple(
            Month(v.slot.rpartition(":")[2], v, codes)
            for v, codes in zip(months, held, strict=True)
        ),
    )


def _months_version(slot: str, months: Sequence[Version]) -> Version:
    """
    One version made of the current versions of a dataset's months, ascending.

    The last month's label and path; its SHA-256 that of every month's slot and SHA-256,
    so a new version of any month changes the ETags.
    """
    last = months[-1]
    digest = hashlib.sha256(
        "\n".join(f"{v.slot}={v.sha256}" for v in months).encode("utf-8")
    ).hexdigest()
    made = [v.downloaded_at for v in months if v.downloaded_at is not None]
    return Version(slot, last.path, last.label, digest, max(made, default=None))


class ProfileCoverage(NamedTuple):
    """
    One variable's profiles at a station as the GUI names them (ADR-047).

    Attributes
    ----------
    unit : str
        The unit of the variable.
    depths : tuple of float
        Every depth with a record [m, positive down], ascending.
    first, last : str
        The first and the last hour with a record, ``YYYY-MM-DDTHH:MM:SSZ``.
    values : int
        The records with a value (one whose QC flag does not count has none).
    """

    unit: str
    depths: tuple[float, ...]
    first: str
    last: str
    values: int


@dataclass(frozen=True)
class Profiles:
    """
    The current profiles of a dataset (ADR-047) as the GUI names them.

    Attributes
    ----------
    dataset : str
        The dataset (``xx.cmems.mooring_profiles``, ``xx.cmems.adcp_profiles``).
    version : Version
        One made of the current version of each of its months (`_months_version`).
    stations : Mapping of str to Mapping of str to ProfileCoverage
        Every station of any month, by code, each variable over every month.
    """

    dataset: str
    version: Version
    stations: Mapping[str, Mapping[str, ProfileCoverage]]


def _month_profiles(path: Path) -> dict[str, dict[str, ProfileCoverage]]:
    """
    Each station's variables in a month's ``profiles.json`` (``obserwator-profiles/1``).

    Raises
    ------
    ObserwatorDataError
        When the file is no profiles index of that form.
    """
    try:
        document = json.loads(path.read_bytes())
        if document.get("schema") != PROFILES_SCHEMA:
            raise ValueError(
                message("reader.unsupported_schema", schema=document.get("schema"))
            )
        return {
            code: {
                name: ProfileCoverage(
                    str(item["unit"]),
                    tuple(float(depth) for depth in item["depths"]),
                    str(item["first"]),
                    str(item["last"]),
                    int(item["values"]),
                )
                for name, item in entry["variables"].items()
            }
            for code, entry in document["stations"].items()
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ObserwatorDataError(
            message("reader.corrupt_json", path=path, exc=exc)
        ) from exc


def read_profiles(dataset: str, months: Sequence[Version]) -> Profiles:
    """
    A dataset's profiles (ADR-047) as the GUI names them: what each station has.

    Each month's index gives every station's variables with their depths, first and
    last hour and values; a station's coverage spans its months, its depths those of
    any month. No profile is read.

    Parameters
    ----------
    dataset : str
        A dataset of the time unit ``profile`` (`builds_profiles`).
    months : sequence of Version
        The current version of each month, ascending; at least one.

    Returns
    -------
    Profiles
        The joined version and every station of any month.

    Raises
    ------
    ObserwatorDataError
        When the index of a month cannot be read.
    """

    def summary() -> dict[str, dict[str, ProfileCoverage]]:
        stations: dict[str, dict[str, ProfileCoverage]] = {}
        for version in months:
            for code, variables in _month_profiles(version.path).items():
                known = stations.setdefault(code, {})
                for name, coverage in variables.items():
                    earlier = known.get(name)
                    known[name] = (
                        coverage
                        if earlier is None
                        else earlier._replace(
                            depths=tuple(sorted({*earlier.depths, *coverage.depths})),
                            last=coverage.last,
                            values=earlier.values + coverage.values,
                        )
                    )
        return stations

    return Profiles(
        dataset, _months_version(f"profiles:{dataset}", months), compact(summary)
    )


@dataclass(frozen=True)
class Snapshot:
    """
    What the root held when it was last read.

    Attributes
    ----------
    catalogs : Mapping of str to Version
        The current catalog of each provider that has one.
    features : Mapping of str to StationFeature
        Every station of those catalogs by its code.
    series : Mapping of str to Series
        The current series of each dataset the root holds.
    error : ObserwatorError or None
        Why the root could not be read; the other fields are then empty.
    analyses : Mapping of str to Version
        The current stored analyses of each provider that has them (ADR-016); not
        part of `key`, since the answers made from them name their version.
    catchments : Version or None
        The current CAMELS-PL catchments (ADR-037), None without any; not part of
        `key` either.
    joined : Mapping of str to frozenset of str
        The codes of the stations each provider's catalog joined (`ProviderAdapter.joins`,
        ADR-036), by the joining provider: those whose properties hold its groups.
    profiles : Mapping of str to Profiles
        The current profiles of each dataset the root holds (ADR-047), by its key.
    """

    catalogs: Mapping[str, Version] = field(default_factory=dict)
    features: Mapping[str, StationFeature] = field(default_factory=dict)
    series: Mapping[str, Series] = field(default_factory=dict)
    error: ObserwatorError | None = None
    layer: Mapping[str, Any] = field(default_factory=dict)
    layer_etag: str = ""
    analyses: Mapping[str, Version] = field(default_factory=dict)
    catchments: Version | None = None
    joined: Mapping[str, frozenset[str]] = field(default_factory=dict)
    profiles: Mapping[str, Profiles] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, ...]:
        """The SHA-256 of every catalog, series and profiles version: the ETags' base."""
        return tuple(
            sorted(
                [f"{slot}={v.sha256}" for slot, v in self.catalogs.items()]
                + [f"{key}={s.version.sha256}" for key, s in self.series.items()]
                + [f"{key}={p.version.sha256}" for key, p in self.profiles.items()]
            )
        )

    def datasets_of(self, code: str) -> list[dict[str, Any]]:
        """The series that hold a station, each with its version and variables' coverage."""
        found = []
        for key, series in self.series.items():
            held = series.stations.get(code)
            if held is None or not held.variables:
                continue
            found.append(
                {
                    "dataset": key,
                    "provider": get_dataset(key).provider,
                    "time_unit": get_dataset(key).time_unit,
                    "year_type": series.year_type,
                    "rows": held.rows,
                    **series.version.to_dict(),
                    "variables": {
                        name: coverage._asdict()
                        for name, coverage in held.variables.items()
                    },
                }
            )
        return found

    def profiles_of(self, code: str) -> list[dict[str, Any]]:
        """
        The profiles that hold a station (ADR-047), each with its version and variables.

        Each variable with its unit, its depths, its first and last hour with a record
        and its values (`ProfileCoverage`).
        """
        return [
            {
                "dataset": key,
                "provider": get_dataset(key).provider,
                "time_unit": get_dataset(key).time_unit,
                **profiles.version.to_dict(),
                "variables": {
                    name: coverage._asdict() for name, coverage in variables.items()
                },
            }
            for key, profiles in self.profiles.items()
            if (variables := profiles.stations.get(code))
        ]


def _of_entry(
    slot: str, entry: StoreEntry | None, label: str | None = None
) -> Version | None:
    """The version of a store entry, None when the entry holds no valid version."""
    if entry is None or entry.version is None or entry.meta is None:
        return None
    path = Path(entry.version)
    programs: Any = entry.meta.extra.get("programs")
    if programs is None:  # stored before 3.13.0, by Hydrolog alone
        hydrolog = entry.meta.extra.get("hydrolog_version")
        programs = {"hydrolog": [hydrolog]} if isinstance(hydrolog, str) else {}
    release = entry.meta.extra.get("release")
    return Version(
        slot,
        path,
        path.parent.name if label is None else label,
        entry.meta.sha256,
        _iso(entry.meta.downloaded_at),
        programs,
        str(release["version"]) if isinstance(release, dict) else None,
    )


def _version(slot: str, root: Path) -> Version | None:
    return _of_entry(slot, current_version(root, slot=slot))


def _month_versions(dataset: str, root: Path) -> list[Version]:
    """The current version of each month of an hourly series (`series_months`)."""
    found = []
    for entry in series_months(root, dataset=dataset):
        path = Path(entry.version) if entry.version is not None else None
        label = (
            None if path is None else f"{path.parent.parent.name}/{path.parent.name}"
        )
        version = _of_entry(entry.slot or "", entry, label)
        if version is not None:
            found.append(version)
    return found


def _series_versions(dataset: str, root: Path) -> list[Version]:
    """
    The current versions of a dataset's series: of an hourly one, each month's.

    Empty when the root holds none.
    """
    if monthly_series(get_dataset(dataset)):
        return _month_versions(dataset, root)
    version = _version(f"series:{dataset}", root)
    return [] if version is None else [version]


def _profile_versions(dataset: str, root: Path) -> list[Version]:
    """
    The current version of each month of a profile dataset (ADR-047), ascending.

    Each month directory of ``profiles/versions/<slug>/`` (no symbolic link) by its
    slot ``profiles:<key>:<YYYY-MM>`` (`current_version`); a month without a version
    is left out. Empty when the root holds none.
    """
    base = root / PROFILES_DIR / get_dataset(dataset).slug
    if not base.is_dir():
        return []
    found = []
    for month in sorted(
        child.name
        for child in base.iterdir()
        if _MONTH.fullmatch(child.name) and child.is_dir() and not child.is_symlink()
    ):
        slot = f"profiles:{dataset}:{month}"
        entry = current_version(root, slot=slot)
        path = None if entry is None or entry.version is None else Path(entry.version)
        version = _of_entry(
            slot, entry, None if path is None else f"{month}/{path.parent.name}"
        )
        if version is not None:
            found.append(version)
    return found


def record_years(held: list[dict[str, Any]]) -> dict[str, str | None]:
    """
    The years of a station's record: from its first to its last value in any series.

    The series of a station are kept per dataset as published; its record spans
    them all, e.g. a synoptic station's climate series before its synoptic one
    (ADR-022), and with them a sea platform's profiles (ADR-047), each from its
    first to its last hour with a record.
    """
    firsts = [v["first"] for d in held for v in d["variables"].values() if v["first"]]
    lasts = [v["last"] for d in held for v in d["variables"].values() if v["last"]]
    return {
        "first": min(firsts)[:4] if firsts else None,
        "last": max(lasts)[:4] if lasts else None,
    }


def _join(
    features: dict[str, StationFeature],
    host: str | None,
    joined: Iterable[StationFeature],
) -> frozenset[str]:
    """
    Join a catalog's stations to the host provider's of the same codes (ADR-036).

    Each station of ``joined`` whose code is a station of ``host`` among ``features``
    adds its nested groups (the properties that are objects and that the host's
    station lacks: CAMELS-PL's ``camels``) to that station's properties; any other is
    dropped, so the joined catalog draws no station of its own. Returns the codes of
    the stations joined.
    """
    codes: set[str] = set()
    for item in joined:
        found = features.get(item.station_code)
        if found is None or found.provider != host:
            continue
        groups = {
            name: value
            for name, value in item.properties.items()
            if isinstance(value, Mapping) and name not in found.properties
        }
        if groups:
            features[item.station_code] = replace(
                found, properties={**found.properties, **groups}
            )
            codes.add(item.station_code)
    return frozenset(codes)


def _layer_entry(feature: StationFeature, snapshot: Snapshot) -> dict[str, Any]:
    """
    One point of the station layer: what the map, the list and the filters need.

    ``groundwater_kind`` (``bore`` or ``spring``) only of a groundwater object, the one
    kind whose catalog entries carry it; ``platform_types`` (the In Situ TAC's types
    joined by spaces, ``TG`` or ``MO``) and ``profiles`` (the profile datasets holding
    it, ADR-047) only of a sea platform that has them.
    """
    props = feature.properties
    held = snapshot.datasets_of(feature.station_code)
    profiled = snapshot.profiles_of(feature.station_code) if snapshot.profiles else []
    lon, lat = feature.geometry if feature.geometry else (None, None)
    groundwater = props.get("groundwater_kind")
    platform = props.get("platform")
    types = platform.get("types") if isinstance(platform, Mapping) else None
    return {
        "code": feature.station_code,
        "name": props.get("name"),
        "river": props.get("river"),
        "provider": feature.provider,
        "kind": props.get("kind"),
        "meteo_kind": props.get("meteo_kind"),
        **({} if groundwater is None else {"groundwater_kind": groundwater}),
        **({"platform_types": types} if types else {}),
        "active": props.get("active"),
        "location_source": props.get("location_source"),
        "lon": lon,
        "lat": lat,
        "datasets": [d["dataset"] for d in held],
        **({"profiles": [p["dataset"] for p in profiled]} if profiled else {}),
        **record_years([*held, *profiled]),
    }


def _months_of(code: str, series: Series, since: str | None = None) -> list[Month]:
    """The months of an hourly series that hold a station, ascending; from ``since`` on."""
    return [
        month
        for month in series.months
        if code in month.stations and (since is None or month.month >= since)
    ]


def _records(
    code: str, series: Series, since: str | None = None
) -> Iterator[NormalizedRecord]:
    """A station's records of a series in time order: of an hourly one, month by month."""
    if not series.months:
        yield from read_series(series.version.path, station=code)
        return
    for month in _months_of(code, series, since):
        yield from read_series(month.version.path, station=code)


def _series_document(
    dataset: str, code: str, series: Series, since: str | None = None
) -> dict[str, Any]:
    """
    A station's whole series of a dataset as one columnar document (`read_series`).

    Of an hourly series (ADR-031), every month holding the station (from the month
    ``since``, ``YYYY-MM``, on when given), each row an hour (``dates`` the UTC times,
    ``YYYY-MM-DDTHH:MM:SSZ``), with each variable's tiers as runs ``[first_row,
    last_row, tier]``: every row of a run that has a value has that tier, rows without
    a value have none and lie inside or between runs.
    """
    descriptor = get_dataset(dataset)
    names = tuple(descriptor.variables)
    dates: list[str] = []
    hydro_year: list[int] = []
    period: list[str | None] = []
    values: dict[str, list[float | None]] = {name: [] for name in names}
    flags: dict[str, list[list[Any]]] = {name: [] for name in names}
    tiers: dict[str, list[list[Any]]] = {name: [] for name in names}
    extremes: dict[str, list[str | None]] = {}
    half_year = descriptor.time_unit == "half_year"
    hourly = bool(series.months)
    if half_year:
        for name in names:
            for field in ("start", "end", "start_precision", "end_precision"):
                extremes[f"{name}_{field}"] = []
    for row, record in enumerate(_records(code, series, since)):
        time = record.time
        dates.append(
            record.date.isoformat()
            if time is None
            else time.isoformat().replace("+00:00", "Z")
        )
        hydro_year.append(record.hydro_year)
        if half_year:
            period.append(record.period)
        for name in names:
            measurement = record.measurements[name]
            values[name].append(
                None if measurement.value is None else float(measurement.value)
            )
            if measurement.flag not in ("value", "missing"):
                flags[name].append([row, measurement.flag])
            if half_year:
                start, end = record.extrema_dates.get(name, (None, None))
                extremes[f"{name}_start"].append(_day(start))
                extremes[f"{name}_end"].append(_day(end))
                given = (record.extrema_precision or {}).get(name, (None, None))
                extremes[f"{name}_start_precision"].append(given[0])
                extremes[f"{name}_end_precision"].append(given[1])
            if hourly and measurement.value is not None and measurement.tier:
                runs = tiers[name]
                if runs and runs[-1][2] == measurement.tier:
                    runs[-1][1] = row
                else:
                    runs.append([row, row, measurement.tier])
    document: dict[str, Any] = {
        "dataset": dataset,
        "station": code,
        "version": series.version.label,
        "sha256": series.version.sha256,
        "year_type": series.year_type,
        "time_unit": descriptor.time_unit,
        "dates": dates,
        "hydro_year": hydro_year,
        "units": dict(descriptor.variables),
        "values": values,
        "flags": flags,
    }
    if half_year:
        document["period"] = period
        document["extremes"] = extremes
    if hourly:
        document["tiers"] = tiers
        document["versions"] = [
            m.version.label for m in _months_of(code, series, since)
        ]
    return document


READER_MODULES = ("pyarrow.parquet", "pyarrow.dataset")
"""What pyarrow imports on its first read of a Parquet file (`import_readers`)."""


def import_readers() -> None:
    """
    Import now what the first read of a station's series would import.

    pyarrow imports its Parquet and dataset modules on its first read of a file, and
    with them pandas when it is installed: about 350 modules, kept for the life of the
    server. Imported during the first request of a series, among the objects of the
    series index it reads (up to 600 MB), they would keep all that memory (`compact`).
    A module pyarrow lacks is left to the read, which manages without it or says so.
    """
    for module in READER_MODULES:
        with contextlib.suppress(ImportError):
            importlib.import_module(module)


class DataRoot:
    """
    The data root, read only, its current versions asked again at most once a minute.

    The first read is made on the first request, which waits for it; every later one
    runs in the background (`snapshot`), so no request waits for the root. Made, it
    imports what a read of a series needs (`import_readers`).

    Parameters
    ----------
    path : Path
        The root.
    reload_after_s : float, optional
        How long a read of the current versions is trusted [s].
    clock : callable, optional
        Monotonic time in seconds.
    background : callable, optional
        Runs a re-read of the root; a daemon thread by default (`in_thread`).
    scope : Instance or None, optional
        The deployment's ``[obserwator.instance]`` (ADR-025): every read is reduced to
        what it serves (`Instance.reduce`), so the station layer, its ETag and every
        route agree; None serves the whole root but the series under the E-OBS data
        policy (`series_datasets`).
    """

    def __init__(
        self,
        path: Path,
        *,
        reload_after_s: float = RELOAD_AFTER_S,
        clock: Callable[[], float] = time.monotonic,
        background: Callable[[Callable[[], None]], None] = in_thread,
        scope: Instance | None = None,
    ) -> None:
        import_readers()
        self.path = path
        self._reload_after_s = reload_after_s
        self._clock = clock
        self._background = background
        self._scope = scope
        self._e_obs = scope is not None and scope.e_obs
        self._lock = threading.Lock()
        self._snapshot: Snapshot | None = None
        self._checked_at = -1e18
        self._refreshing = False
        self._versions: tuple[tuple[str, str], ...] | None = None
        self._series_docs: OrderedDict[tuple[str, ...], tuple[dict[str, Any], int]] = (
            OrderedDict()
        )
        self._series_cells = 0
        self._stations_files: OrderedDict[tuple[str, ...], bytes] = OrderedDict()
        self._docs_lock = threading.Lock()
        self._export_lock = threading.Lock()
        self._served: tuple[tuple[str, str], ServedCatchments] | None = None
        self._served_lock = threading.Lock()

    def _current(self) -> tuple[tuple[str, str], ...]:
        """
        The slot and SHA-256 of every current version read (the pointers only).

        Of each catalog, series and profiles; of an hourly series and of profiles, of
        each month's version.
        """
        found = []
        for slot in CATALOG_SLOTS.values():
            version = _version(slot, self.path)
            if version is not None:
                found.append((slot, version.sha256))
        for key in series_datasets(self._e_obs):
            found.extend((v.slot, v.sha256) for v in _series_versions(key, self.path))
        for key in profile_datasets():
            found.extend((v.slot, v.sha256) for v in _profile_versions(key, self.path))
        return tuple(found)

    def _analyses(self) -> dict[str, Version]:
        """The current stored analyses of each provider that has them (ADR-016)."""
        return {
            provider: version
            for provider, slot in ANALYSES_SLOTS.items()
            if (version := _version(slot, self.path)) is not None
        }

    def snapshot(self) -> Snapshot:
        """
        The current versions, read again in the background after a minute.

        Only the first call reads the root itself (the others wait for it); later, the
        call that finds the read older than a minute starts one re-read (`background`)
        and every call takes the last snapshot until that re-read replaces it.

        Returns
        -------
        Snapshot
            The catalogs, series, station layer and stored analyses' versions;
            ``error`` when the root cannot be read (the GUI then shows the error and
            serves no stations). A new version of stored analyses alone keeps what
            was read of the catalogs and series.
        """
        with self._lock:
            if self._snapshot is None:
                self._checked_at = self._clock()
                self._reread()
                assert self._snapshot is not None
                return self._snapshot
            if (
                self._refreshing
                or self._clock() - self._checked_at < self._reload_after_s
            ):
                return self._snapshot
            self._checked_at = self._clock()
            self._refreshing = True
            last = self._snapshot
        try:
            self._background(self._refresh)
        except BaseException:
            with self._lock:
                self._refreshing = False
            raise
        return self._snapshot or last

    def _refresh(self) -> None:
        """One re-read of the root behind the requests (`snapshot`)."""
        try:
            self._reread()
        finally:
            with self._lock:
                self._refreshing = False

    def _reread(self) -> None:
        """Read the current versions; the catalogs and series again when they changed."""
        try:
            versions = self._current()
            analyses = self._analyses()
            catchments = _version(CATCHMENTS_SLOT, self.path)
        except ObserwatorError as exc:
            self._snapshot, self._versions = Snapshot(error=exc), None
            return
        snapshot, known = self._snapshot, self._versions
        if snapshot is None or versions != known:
            snapshot = self._read()
            known = versions if snapshot.error is None else None
        if snapshot.error is None and (
            snapshot.analyses != analyses or snapshot.catchments != catchments
        ):
            snapshot = replace(snapshot, analyses=analyses, catchments=catchments)
        self._snapshot, self._versions = snapshot, known

    def _read(self) -> Snapshot:
        try:
            catalogs = {
                provider: version
                for provider, slot in CATALOG_SLOTS.items()
                if (version := _version(slot, self.path)) is not None
            }
            features: dict[str, StationFeature] = {}
            joining: dict[str, list[StationFeature]] = {}
            for provider, version in catalogs.items():
                if get_provider(provider).adapter.joins is not None:
                    joining[provider] = list(read_catalog(version.path))
                    continue
                for feature in read_catalog(version.path):
                    features[feature.station_code] = (
                        feature
                        if feature.provider == provider
                        else StationFeature(
                            feature.station_code,
                            feature.geometry,
                            feature.properties,
                            provider,
                        )
                    )
            series: dict[str, Series] = {}
            for key in series_datasets(self._e_obs):
                versions = _series_versions(key, self.path)
                if monthly_series(get_dataset(key)) and versions:
                    series[key] = read_months(key, versions)
                elif versions:
                    series[key] = read_held(key, versions[0])
            profiles: dict[str, Profiles] = {}
            for key in profile_datasets():
                months = _profile_versions(key, self.path)
                if months:
                    profiles[key] = read_profiles(key, months)
        except ObserwatorError as exc:
            return Snapshot(error=exc)
        if self._scope is not None:
            catalogs, features, kept = self._scope.reduce(
                catalogs, features, {**series, **profiles}
            )
            series = {k: v for k, v in kept.items() if isinstance(v, Series)}
            profiles = {k: v for k, v in kept.items() if isinstance(v, Profiles)}
        joined = {
            provider: _join(features, get_provider(provider).adapter.joins, items)
            for provider, items in joining.items()
            if provider in catalogs
        }
        snapshot = Snapshot(catalogs, features, series, profiles=profiles)
        layer = [_layer_entry(feature, snapshot) for feature in features.values()]
        scope = () if self._scope is None else (self._scope.key,)
        return Snapshot(
            catalogs,
            features,
            series,
            None,
            {"count": len(layer), "stations": layer},
            etag_of("stations", snapshot.key, *scope),
            joined=joined,
            profiles=profiles,
        )

    def series_document(
        self, dataset: str, code: str, *, since: str | None = None
    ) -> tuple[dict[str, Any], str]:
        """
        A station's whole series of a dataset as one columnar document.

        Parameters
        ----------
        dataset : str
            A dataset the snapshot holds.
        code : str
            A station of its index.
        since : str or None, optional
            Of an hourly series, the first month read (``YYYY-MM``): a range of a long
            record reads and keeps only its months (the chart of „teraz”, ADR-030's step O6); None
            reads every month. Ignored for any other series.

        Returns
        -------
        tuple of (dict, str)
            ``dates`` (of an hourly series the UTC hours), ``hydro_year``,
            ``period`` (half-years), ``units``, ``values`` (null = no value),
            ``flags`` (``[[row, flag], …]`` of the flags other than ``value`` and
            ``missing``), ``extremes`` (half-years: ``<V>_start``, ``<V>_end``),
            ``tiers`` and ``versions`` (hourly series: each variable's runs
            ``[first_row, last_row, tier]`` and the months' versions read) and the
            version; and its ETag base.

        Raises
        ------
        KeyError
            When the snapshot holds no such dataset or station.
        """
        snapshot = self.snapshot()
        series = snapshot.series[dataset]
        if code not in series.stations:
            raise KeyError(code)
        since = since if series.months else None
        key: tuple[str, ...] = (dataset, series.version.sha256, code)
        if since is not None:
            key += (since,)
        with self._docs_lock:
            hit = self._series_docs.get(key)
            if hit is not None:
                self._series_docs.move_to_end(key)
                return hit[0], etag_of("series", key)
        document = compact(lambda: _series_document(dataset, code, series, since))
        size = series_cells(document)
        with self._docs_lock:
            made = self._series_docs.pop(key, None)
            self._series_cells += size - (0 if made is None else made[1])
            self._series_docs[key] = (document, size)
            while len(self._series_docs) > 1 and (
                len(self._series_docs) > SERIES_DOCUMENTS
                or self._series_cells > SERIES_CELLS
            ):
                _, (_, dropped) = self._series_docs.popitem(last=False)
                self._series_cells -= dropped
        return document, etag_of("series", key)

    def stations_file(
        self,
        fmt: StationsFormat,
        provider: str | None,
        kind: Kind | None,
    ) -> bytes:
        """
        The stations of the current catalogs as `export_stations` writes them.

        Those of a provider whose catalog joins another's stations (CAMELS-PL's of
        IMGW-PIB's gauges, ADR-036) are left out with their catalog, as on the map.

        One export runs at a time (it reads every series index: seconds on a full
        root); the `STATIONS_FILES` most recent stay in memory per current versions.

        Parameters
        ----------
        fmt : {"geojson", "csv"}
            The format.
        provider : str or None
            The provider's stations only; None for every one.
        kind : {"hydro", "meteo", "groundwater", "sea"} or None
            The stations of this kind only; None for every kind.

        Returns
        -------
        bytes
            The file, UTF-8.

        Raises
        ------
        ObserwatorError
            When the root holds no catalog of ``provider`` or no station of ``kind``.
        """
        key = (fmt, provider or "", kind or "", *self.snapshot().key)
        with self._docs_lock:
            hit = self._stations_files.get(key)
            if hit is not None:
                self._stations_files.move_to_end(key)
                return hit
        with self._export_lock:
            with self._docs_lock:
                hit = self._stations_files.get(key)
            if hit is None:
                lines = export_stations(
                    self.path,
                    provider=provider,
                    kind=kind,
                    format=fmt,
                    keep=self._keeps,
                )
                hit = "".join(lines).encode("utf-8")
                with self._docs_lock:
                    self._stations_files[key] = hit
                    while len(self._stations_files) > STATIONS_FILES:
                        self._stations_files.popitem(last=False)
        return hit

    def catchments(self, snapshot: Snapshot) -> ServedCatchments | None:
        """
        The current catchments as the deployment serves them, read once per version.

        Read again when the catchments or IMGW-PIB's catalog change: an instance's
        ``keep`` locates each gauge by its catalog entry (ADR-025, ADR-037).

        Parameters
        ----------
        snapshot : Snapshot
            The snapshot of the request.

        Returns
        -------
        ServedCatchments or None
            The version's index and the summaries of the gauges served; None when the
            root holds no catchments.

        Raises
        ------
        ObserwatorError
            When the version differs from its sidecar.
        """
        version = snapshot.catchments
        if version is None:
            return None
        catalog = snapshot.catalogs.get(CATCHMENTS_PROVIDER)
        key = (version.sha256, "" if catalog is None else catalog.sha256)
        with self._served_lock:
            if self._served is None or self._served[0] != key:
                keep = None if self._scope is None else self._scope.keeps
                self._served = (key, read_served(version.path, self.path, keep))
            return self._served[1]

    def _keeps(self, feature: StationFeature) -> bool:
        """Whether the stations file holds a station: its provider's own, served."""
        if get_provider(feature.provider).adapter.joins is not None:
            return False
        return self._scope is None or self._scope.keeps(feature)
