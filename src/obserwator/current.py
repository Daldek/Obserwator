"""
The current values of any provider's stations: ``current read`` (ADR-043).

One neutral reading of current data beside IMGW-PIB's own views (``current hydro``,
``current meteo``, …, which stay as they are): `read_current` asks the source of current
data of one provider and kind of station (`CURRENT_SOURCES`) and returns
``obserwator-current/1``, one row per station and variable with a value
(``{provider, station, variable, value, unit, time, flag, tier}``), the unit of the
registry of variables (`obserwator.variables`) and the lines of the provider it read
(ADR-012). Each provider's adapter reads its own answers
(`obserwator.providers.ProviderAdapter.current_values`); every answer of a capture
dataset goes to the capture spool as the library's requests keep them (ADR-030 D7).

The servers apply ``[obserwator.instance]`` (ADR-025) and the publication state of the
source (ADR-030 D5) before they call it; the library and the CLI read every provider,
Gdańskie Wody with its key (ADR-034).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from types import MappingProxyType
from typing import TYPE_CHECKING, ClassVar, Literal

from obserwator.attribution import (
    Attribution,
    attribution,
    dataset_origins,
    days_text,
    fills,
    years_text,
)
from obserwator.datasets import KINDS, Kind, get_dataset, get_provider, providers
from obserwator.exceptions import ObserwatorValidationError
from obserwator.fetch import DEFAULT_TIMEOUT
from obserwator.messages import Message, message
from obserwator.models import Tier
from obserwator.providers.base import CurrentValue
from obserwator.variables import get_variable, source_codes

if TYPE_CHECKING:  # the store loads only for a reading that needs its types
    from obserwator.store.types import Notice, NoticeHook

__all__ = [
    "CURRENT_BY_STATION",
    "CURRENT_KINDS",
    "CURRENT_SOURCES",
    "CURRENT_VARIABLES",
    "CurrentReading",
    "CurrentRow",
    "read_current",
]


@dataclass(frozen=True, kw_only=True)
class CurrentRow:
    """
    One current value of a station: a row of ``obserwator-current/1`` (ADR-043).

    Attributes
    ----------
    provider : str
        The provider's id (`obserwator.datasets.providers`).
    station : str
        The station's code, of the provider's ``station_code_pattern``.
    variable : str
        The id of the registry's variable (`obserwator.variables`).
    value : float
        The value as the provider publishes it.
    unit : str
        The variable's unit, as every file of Obserwator writes it (``cm``,
        ``m3/s``, ``degC``).
    time : datetime.datetime
        When the provider says the value holds, UTC: a measurement's time, or the
        start of the hour or ten minutes of a value the provider labels so.
    flag : {"value", "missing", "no_phenomenon", "accumulated"}
        The series' flag of the value (`obserwator.models.Flag`): ``value`` for every
        current value read so far.
    tier : {"verified", "telemetry", "operational"}
        The tier of the source (ADR-030 D1): ``operational`` for every source of
        current data.
    period : str or None
        Of a sum, the ISO 8601 duration it covers (precipitation: ``PT10M`` of
        IMGW-PIB and ČHMÚ, ``PT1H`` of Gdańskie Wody); None (left out of the
        document) for a value of its instant.
    """

    PROPERTIES: ClassVar[tuple[str, ...]] = ("station_code",)

    provider: str
    station: str
    variable: str
    value: float
    unit: str
    time: datetime
    flag: Literal["value", "missing", "no_phenomenon", "accumulated"]
    tier: Tier
    period: str | None = field(default=None, metadata={"omit_none": True})

    @property
    def station_code(self) -> str:
        """The present name of ``station``, which goes in 4.0.0 (ADR-069)."""
        return self.station


@dataclass(frozen=True)
class CurrentReading:
    """
    The current values of one provider's stations of one kind: ``obserwator-current/1``.

    Attributes
    ----------
    provider : str
        The provider read.
    kind : {"hydro", "meteo", "groundwater"}
        The kind of station read.
    rows : tuple of CurrentRow
        One per station and variable with a value: the stations in the order of the
        provider's answers, the variables in `CURRENT_VARIABLES` order.
    attribution : tuple of str
        The lines of the data read (ADR-012, Nogat DEV §20).
    terms_notice : tuple of str
        The terms lines of those data.
    """

    SCHEMA: ClassVar[str] = "obserwator-current/1"

    provider: str
    kind: Kind
    rows: tuple[CurrentRow, ...]
    attribution: tuple[str, ...]
    terms_notice: tuple[str, ...]


CURRENT_SOURCES: Mapping[tuple[str, Kind], tuple[str, ...]] = MappingProxyType(
    {
        (provider.id, kind): (provider.adapter.current_sources[kind],)
        for provider in providers()
        for kind in KINDS
        if kind in provider.adapter.current_sources
    }
)
"""
The datasets whose answers give the current values of each provider and kind.

``(provider, kind)`` to the keys of the datasets read: a capture dataset (ADR-030), or
the month files of ``GDANSKIEWODY`` (ADR-034), whose publication state (ADR-030 D5)
the servers honour.
"""
CURRENT_KINDS: Mapping[str, tuple[Kind, ...]] = MappingProxyType(
    {
        provider: tuple(kind for owner, kind in CURRENT_SOURCES if owner == provider)
        for provider in dict.fromkeys(owner for owner, _ in CURRENT_SOURCES)
    }
)
"""The kinds of station of each provider with current data, in ``KINDS`` order."""
CURRENT_VARIABLES: Mapping[tuple[str, Kind], tuple[str, ...]] = MappingProxyType(
    {
        (provider, kind): tuple(
            dict.fromkeys(
                variable
                for variable in source_codes(provider, keys[0]).values()
                if kind in get_variable(variable).kinds
            )
        )
        for (provider, kind), keys in CURRENT_SOURCES.items()
    }
)
"""The registry's variables of each provider and kind, in the registry's order."""
STATIONS_FAILED = "stations_failed"
"""The notice of a reading without the stations whose own files could not be read."""
CURRENT_BY_STATION: frozenset[tuple[str, Kind]] = frozenset(
    (provider.id, kind)
    for provider in providers()
    for kind in provider.adapter.current_by_station
)
"""The providers and kinds read for one station only (ČHMÚ's meteorological data)."""


def _kind_text(kind: str) -> str:
    """A kind of data in words, for a sentence; the word itself when it is none."""
    words = {
        "hydro": message("current.kind_hydro"),
        "meteo": message("current.kind_meteo"),
        "groundwater": message("current.kind_groundwater"),
        "sea": message("current.kind_sea"),
    }
    return words.get(kind, kind)


def _wanted(
    variables: str | Sequence[str] | None, provider: str, kind: Kind
) -> tuple[str, ...]:
    """The variables asked, each one of the provider's and kind's, in their order."""
    served = CURRENT_VARIABLES[provider, kind]
    if variables is None:
        return served
    given = [variables] if isinstance(variables, str) else list(variables)
    names = list(
        dict.fromkeys(part.strip() for item in given for part in str(item).split(","))
    )
    if not names or "" in names:
        raise ObserwatorValidationError(
            message("current.no_variables"),
            details={"option": "variables", "value": variables},
        )
    for name in names:
        if name not in served:
            raise ObserwatorValidationError(
                message(
                    "current.variable_not_served",
                    variable=name,
                    kind=_kind_text(kind),
                    provider=get_provider(provider).short_name,
                    variables=", ".join(served),
                ),
                details={"option": "variables", "value": name, "allowed": list(served)},
            )
    return tuple(name for name in served if name in names)


def check_request(
    *,
    provider: str,
    kind: str,
    station: str | None = None,
    variables: str | Sequence[str] | None = None,
) -> tuple[str, Kind, tuple[str, ...]]:
    """
    Check a request of `read_current` without any request to the provider.

    Parameters
    ----------
    provider, kind, station, variables
        As `read_current` takes them.

    Returns
    -------
    tuple
        The provider's id, the kind and the variables asked, in `CURRENT_VARIABLES`
        order.

    Raises
    ------
    ObserwatorValidationError
        ``details.option`` ``provider`` for a provider without current data,
        ``kind`` for a kind it has none of, ``station`` for a code outside its
        ``station_code_pattern`` or a read of every station of a kind read per
        station only (`CURRENT_BY_STATION`), ``variables`` for a variable it does not
        give.
    """
    owner = get_provider(provider)
    if owner.id not in CURRENT_KINDS:
        raise ObserwatorValidationError(
            message(
                "current.no_current_data",
                provider=owner.id,
                providers=", ".join(CURRENT_KINDS),
            ),
            details={
                "option": "provider",
                "value": provider,
                "allowed": list(CURRENT_KINDS),
            },
        )
    kinds = CURRENT_KINDS[owner.id]
    if kind not in kinds:
        raise ObserwatorValidationError(
            message(
                "current.kind_not_served",
                provider=owner.short_name,
                kind=_kind_text(kind),
            ),
            details={"option": "kind", "value": kind, "allowed": list(kinds)},
        )
    chosen = next(item for item in kinds if item == kind)
    wanted = _wanted(variables, owner.id, chosen)
    if (
        station is not None
        and re.fullmatch(owner.station_code_pattern, station) is None
    ):
        raise ObserwatorValidationError(
            message(
                "current.station_not_of_provider",
                station=station,
                provider=owner.id,
                pattern=owner.station_code_pattern,
            ),
            details={
                "option": "station",
                "value": station,
                "pattern": owner.station_code_pattern,
            },
        )
    if station is None and (owner.id, chosen) in CURRENT_BY_STATION:
        raise ObserwatorValidationError(
            message(
                "current.station_required",
                provider=owner.short_name,
                kind=_kind_text(chosen),
            ),
            details={"option": "station", "reason": "per_station"},
        )
    return owner.id, chosen, wanted


def _rows(
    values: Iterable[CurrentValue],
    provider: str,
    tier: Tier,
    order: Sequence[str],
) -> tuple[CurrentRow, ...]:
    """
    The rows of the values, the newest of a station and variable once.

    The stations in their first order, each station's variables in ``order``.
    """
    stations: dict[str, dict[str, CurrentValue]] = {}
    for value in values:
        held = stations.setdefault(value.station, {})
        kept = held.get(value.variable)
        if kept is None or value.time >= kept.time:
            held[value.variable] = value
    return tuple(
        CurrentRow(
            provider=provider,
            station=station,
            variable=variable,
            value=held[variable].value,
            unit=get_variable(variable).unit,
            time=held[variable].time.astimezone(UTC),
            flag="value",
            tier=tier,
            period=held[variable].period,
        )
        for station, held in stations.items()
        for variable in order
        if variable in held
    )


def _lines(source: str, rows: Sequence[CurrentRow], today: date) -> Attribution:
    """
    The processed lines of the data of ``source`` (ADR-012).

    A provider whose line names the years and the day of its data (PIG-PIB's W,
    ADR-035) has them filled: the years of the rows (today's without rows) and today.
    """
    origins = dataset_origins(source)
    if fills(get_dataset(source).license.attribution) != "W":
        return attribution(*origins)
    years = {row.time.year for row in rows} or {today.year}
    return attribution(*origins, period=years_text(years), date=days_text([today]))


def read_current(
    *,
    provider: str,
    kind: str,
    station: str | None = None,
    variables: str | Sequence[str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    on_notice: NoticeHook | None = None,
) -> CurrentReading:
    """
    Read the current values of a provider's stations of one kind (``current read``).

    The source of each provider and kind (`CURRENT_SOURCES`, ADR-043): IMGW-PIB's
    current-data API (``api/data/hydro`` and ``api/data/meteo``, the answers ``current
    hydro`` and ``current meteo`` read); ČHMÚ's ``now`` files (hydrological: one per
    station, every station of the ``now`` metadata without ``station``;
    meteorological: one station only); PIG-PIB's automatic points (``mwp_auto``'s
    table 2, the newest hour of each point of the last 7 days); Gdańskie Wody's hourly
    values (the newest hour of each station's quantity, with the key, ADR-034). A
    value without its time, a station the answers do not hold (404) and a variable
    without a value give no row.

    Parameters
    ----------
    provider : str
        The id of a provider with current data (`CURRENT_KINDS`: ``IMGW``, ``CHMU``,
        ``PIG``, ``GDANSKIEWODY``), or its key prefix.
    kind : {"hydro", "meteo", "groundwater"}
        The kind of station, one of the provider's (`CURRENT_KINDS`).
    station : str or None, optional
        One station's code, of the provider's ``station_code_pattern`` (``datasets
        providers``); None reads every station, but of a kind read per station only
        (`CURRENT_BY_STATION`).
    variables : str or sequence of str or None, optional
        The ids of the variables (`obserwator.variables`) to read, comma-separated
        text or a sequence, each one of `CURRENT_VARIABLES` of the provider and kind;
        None reads all of them.
    timeout : float, optional
        Timeout of each request in seconds.
    on_notice : NoticeHook or None, optional
        Receives the warning ``no_current_values`` when ``station`` is given and has no
        row, and ``stations_failed`` when stations are left out because their own files
        could not be read (ČHMÚ's hydrological data, a file per station).

    Returns
    -------
    CurrentReading
        ``obserwator-current/1``: the provider, the kind, one row per station and
        variable with a value, and the lines of the data read.

    Raises
    ------
    ObserwatorValidationError
        For a provider without current data, another kind, a code outside the
        provider's grammar, every station of a kind read per station only or a
        variable the source does not give (`check_request`).
    ObserwatorConnectionError
        If a request gets no answer or an HTTP error (``source_unavailable``); of
        ČHMÚ's files of every station, when most of them fail or twelve in a row.
    ObserwatorDataError
        If an answer cannot be read.
    ObserwatorError
        ``forbidden`` without the provider's key (Gdańskie Wody: ``details.reason``
        ``missing_credentials`` or ``invalid_credentials``).

    Examples
    --------
    >>> reading = read_current(provider="IMGW", kind="hydro", station="149190310")
    >>> [(row.variable, row.value, row.unit) for row in reading.rows]
    [('H', 162.0, 'cm'), ('T', 6.4, 'degC')]
    """
    owner, chosen, wanted = check_request(
        provider=provider, kind=kind, station=station, variables=variables
    )
    adapter = get_provider(owner).adapter
    source = CURRENT_SOURCES[owner, chosen][0]
    values = adapter.current_values(
        chosen,
        station=station,
        variables=frozenset(wanted),
        timeout=timeout,
        on_notice=on_notice,
    )
    rows = _rows(values, owner, get_dataset(source).tier, wanted)
    if station is not None and not rows and on_notice is not None:
        on_notice(no_values(owner, station))
    lines = _lines(source, rows, datetime.now(UTC).date())
    return CurrentReading(owner, chosen, rows, lines.attribution, lines.terms_notice)


def of_station(notices: Iterable[Notice], provider: str, station: str) -> list[Notice]:
    """
    The notices of a whole reading as those of one of its stations (a server's snapshot).

    ``stations_failed`` names every station left out: it becomes the one of ``station``
    when that is among them, and goes when it is not.
    """
    from obserwator.store.types import Notice

    found = []
    for notice in notices:
        if notice.code == STATIONS_FAILED and isinstance(notice.message, Message):
            if station not in str(notice.message.params["stations"]).split(", "):
                continue
            text = message(
                "current.station_failed",
                provider=get_provider(provider).short_name,
                station=station,
            )
            found.append(Notice("warning", STATIONS_FAILED, text))
        else:
            found.append(notice)
    return found


def no_values(provider: str, station: str) -> Notice:
    """The warning of a reading of one station without a row."""
    from obserwator.store.types import Notice

    return Notice(
        "warning",
        "no_current_values",
        message("current.no_values", provider=provider, station=station),
    )


def current_urls(*, provider: str, kind: str, station: str | None = None) -> list[str]:
    """
    The addresses a `read_current` asks first: the plan of ``current read --check``.

    Parameters
    ----------
    provider, kind, station
        As `read_current` takes them (checked by `check_request`).

    Returns
    -------
    list of str
        The source's addresses known before any answer: IMGW-PIB's API answer, ČHMÚ's
        station file or ``now`` metadata, PIG-PIB's table, Gdańskie Wody's station
        list.
    """
    owner, chosen, _ = check_request(provider=provider, kind=kind, station=station)
    return get_provider(owner).adapter.current_urls(chosen, station=station)
