"""
The hours of a station after its newest stored hour, asked of its provider now (ADR-030's step O6).

`LiveTail` keeps what it asked, so that a server never sends one request to a provider per
request of a client: each station's tail 10 minutes, at most 500 stations, one request per
station at a time and one live request for the whole server. The adapter of the provider
(`ProviderAdapter.live_tail`) asks hydro-back with the smallest ``hoursInterval`` it takes
that reaches the hours since the newest stored one and one more, at most 1,009, or ČHMÚ's
``now`` file, and hands every answer to the capture spool (ADR-030 D7). The GUI's chart of
„teraz” and the command ``series subdaily`` (ADR-065) read it. A failed request leaves the
hours of the one before beside its error, but on a server for the public, which serves no
hour asked of a provider longer than those 10 minutes.

Every request to a provider is one app record ``upstream_fetch`` (`upstream_record`): its
source, duration, outcome and error code, never a client's address.
"""

from __future__ import annotations

import itertools
import logging
import math
import threading
import time
from array import array
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from obserwator._jsonable import iso_utc
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorError
from obserwator.fetch import DEFAULT_TIMEOUT
from obserwator.messages import Message, message
from obserwator.store.subdaily import tail_hours

if TYPE_CHECKING:
    from obserwator.nogat_logging import ServerLog
    from obserwator.providers.base import Answer

__all__ = ["LiveTail", "Tail"]

_LOG = logging.getLogger(__name__)
FETCH_EVENT = "upstream_fetch"
"""The ``event`` of the app record of a request to a provider (`log_fetch`, `log_tail`)."""
TAIL_TTL_S = 600.0
"""How long a station's live tail is served before it is asked again (ADR-030's step O6)."""
TAIL_RETRY_S = 60.0
"""How long a failed live tail keeps its station from being asked again."""
TAIL_STATIONS = 500
"""How many stations' live tails stay in memory at most."""
TAIL_HOURS = 1009
"""
The most hours a live tail asks back: hydro-back's longest ``hoursInterval``, all the
hours it gives (42 days and one), so a tail asked that far covers any stored hour
(`Tail.covers`): there is nothing further back to ask.
"""

_HOUR = timedelta(hours=1)
_SERIALS = itertools.count(1)
"""The serial numbers of the tails of the process, each new one the next."""


def upstream_record(
    log: ServerLog | None, text: Message, error: BaseException | None
) -> None:
    """
    One app record ``upstream_fetch``, its level by the request's outcome.

    ``info`` for an answer, ``warning`` for an `ObserwatorError`, ``error`` with the
    trace for any other exception (a defect of this program). The GUI's records
    (`log_fetch`, `log_tail`) and those of a public REST server (`obserwator.api.public`).
    """
    level = logging.INFO
    info = None
    if isinstance(error, ObserwatorError):
        level = logging.WARNING
    elif error is not None:
        level = logging.ERROR
        info = (type(error), error, error.__traceback__)
    if log is not None:
        log.application(level, FETCH_EVENT, str(text), info)
    else:
        _LOG.log(level, "%s", text, exc_info=info, extra={"event": FETCH_EVENT})


def _utc() -> datetime:
    """The current UTC time."""
    return datetime.now(UTC)


def utc_hour(moment: datetime) -> datetime:
    """The start of the UTC hour of an instant."""
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def tail_asked(since: datetime | None, now: datetime) -> int:
    """
    The hours a live tail asks back: those since ``since``, and one.

    Parameters
    ----------
    since : datetime or None
        The newest stored hour of the station (UTC); None when none is stored.
    now : datetime
        The current time.

    Returns
    -------
    int
        The whole hours from ``since`` to the current hour and one more, at least 1
        and at most `TAIL_HOURS`; `TAIL_HOURS` without a stored hour.
    """
    if since is None:
        return TAIL_HOURS
    return max(1, min(TAIL_HOURS, (utc_hour(now) - since) // _HOUR + 1))


def log_tail(
    log: ServerLog | None,
    provider: str,
    seconds: float,
    *,
    hours: int = 0,
    error: BaseException | None = None,
) -> None:
    """
    One app record ``upstream_fetch`` of a live tail's request (`upstream_record`).

    Its provider, duration, the hours it gave or its error code; never a client's
    address or the station asked.

    Parameters
    ----------
    log : ServerLog or None
        The server's logs; None logs through `logging`.
    provider : str
        The provider asked.
    seconds : float
        How long the request took.
    hours : int, optional
        The hours with a value it gave.
    error : BaseException or None, optional
        Why the request failed; None when it answered.
    """
    name = get_provider(provider).short_name
    duration_ms = round(seconds * 1000)
    if error is not None:
        text = message(
            "gui.server.tail_failed",
            provider=name,
            duration_ms=duration_ms,
            code=error.code if isinstance(error, ObserwatorError) else "internal_error",
            reason=str(error),
        )
    else:
        text = message(
            "gui.server.tail_hours", provider=name, duration_ms=duration_ms, hours=hours
        )
    upstream_record(log, text, error)


@dataclass(frozen=True)
class Tail:
    """
    The live tail of one station: the full hours of its provider's answers, in memory.

    Attributes
    ----------
    start : datetime or None
        The first hour of ``values`` (UTC); None without any hour.
    values : Mapping of str to array of float
        Per variable the value of every hour from ``start`` (NaN without one), each
        column as long as the others: the hours after the stored ones when it was asked.
    asked_at : datetime or None
        When it was asked (UTC).
    hours : int
        The hours it asked back (`tail_asked`); hydro-back's answer reaches at least as
        far (the smallest ``hoursInterval`` it takes that reaches them).
    fetched_at : str or None
        When the answers came (UTC, ISO 8601 with ``Z``); None before any came.
    error : ObserwatorError or None
        Why the last request failed (its values are then those of the request before
        it, if any); None when it was answered.
    serial : int
        Unique in the process for each answer or failure (the ETags).
    """

    start: datetime | None = None
    values: Mapping[str, array[float]] = field(default_factory=dict)
    asked_at: datetime | None = None
    hours: int = 0
    fetched_at: str | None = None
    error: ObserwatorError | None = None
    serial: int = 0

    def covers(self, since: datetime | None) -> bool:
        """Whether its answers reach back to the newest stored hour ``since``."""
        if self.hours >= TAIL_HOURS:
            return True
        return (
            since is not None
            and self.asked_at is not None
            and self.asked_at - self.hours * _HOUR <= since
        )

    def hours_after(
        self, since: datetime | None, first: datetime | None = None
    ) -> tuple[list[datetime], dict[str, list[float | None]]]:
        """
        Its hours after the newest stored one ``since`` and from ``first`` on.

        Returns
        -------
        tuple of (list of datetime, dict)
            Every hour from the first to the last with a value (UTC) and each
            variable's value of each (None without one); empty without any.
        """
        if self.start is None or not self.values:
            return [], {}
        count = max(len(column) for column in self.values.values())
        low = 0
        if since is not None:
            low = max(low, (since - self.start) // _HOUR + 1)
        if first is not None:
            low = max(low, (first - self.start) // _HOUR)
        rows = [
            row
            for row in range(low, count)
            if any(not math.isnan(column[row]) for column in self.values.values())
        ]
        if not rows:
            return [], {}
        lo, hi = rows[0], rows[-1]
        times = [self.start + row * _HOUR for row in range(lo, hi + 1)]
        values = {
            name: [
                None if math.isnan(value) else value for value in column[lo : hi + 1]
            ]
            for name, column in self.values.items()
        }
        return times, values


def _columns(
    found: Mapping[str, Mapping[datetime, float]], since: datetime | None
) -> tuple[datetime | None, dict[str, array[float]]]:
    """The hours after ``since`` of a live tail (`tail_hours`): one column per variable."""
    kept = {
        name: [
            (moment, value)
            for moment, value in hours.items()
            if since is None or moment > since
        ]
        for name, hours in found.items()
    }
    kept = {name: pairs for name, pairs in kept.items() if pairs}
    if not kept:
        return None, {}
    start = min(pairs[0][0] for pairs in kept.values())
    end = max(pairs[-1][0] for pairs in kept.values())
    count = (end - start) // _HOUR + 1
    columns: dict[str, array[float]] = {}
    for name, pairs in kept.items():
        column = array("d", [math.nan]) * count
        for moment, value in pairs:
            column[(moment - start) // _HOUR] = value
        columns[name] = column
    return start, columns


TailFetch = Callable[[str, str, int], Sequence["Answer"]]
"""``fetch(provider, code, hours)``: the answers of a station's live tail."""


def _adapter_tail(provider: str, code: str, hours: int) -> tuple[Answer, ...]:
    """A station's live tail from its provider's adapter, every answer spooled (ADR-030 D7)."""
    return get_provider(provider).adapter.live_tail(
        code, hours=hours, timeout=DEFAULT_TIMEOUT
    )


class LiveTail:
    """
    The live tails of stations for the chart of „teraz” (ADR-030's step O6), kept in memory.

    A station's tail is asked when the newest stored hour of its series is older than
    the current hour, at most once per `TAIL_TTL_S` while it reaches that hour (a
    failure keeps the station from being asked for `TAIL_RETRY_S`), for at most
    `TAIL_STATIONS` stations (the least recently served goes first), one request per
    station at a time and one live request for the whole server. Its provider's adapter
    writes every answer to the capture spool (ADR-030 D7); only the hours after the
    stored ones are kept here.

    Parameters
    ----------
    fetch : callable, optional
        ``fetch(provider, code, hours)`` returning the answers of a station's tail;
        `ProviderAdapter.live_tail` of its provider by default, recorded answers in
        tests.
    clock : callable, optional
        Monotonic time in seconds.
    now : callable, optional
        The current UTC time.
    log : ServerLog or None, optional
        Where each request is logged (`log_tail`).
    stations : int, optional
        How many stations' tails stay in memory at most.
    public : callable, optional
        Whether the answers go out to anybody, asked per failure: then a failed request
        keeps no hours of the one before. False by default.
    """

    def __init__(
        self,
        fetch: TailFetch | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = _utc,
        log: ServerLog | None = None,
        stations: int = TAIL_STATIONS,
        public: Callable[[], bool] = lambda: False,
    ) -> None:
        self._fetch = fetch or _adapter_tail
        self._clock = clock
        self._now = now
        self._log = log
        self._stations = stations
        self._public = public
        self._tails: OrderedDict[tuple[str, str], tuple[float, Tail]] = OrderedDict()
        self._state = threading.Condition()
        self._asking: set[tuple[str, str]] = set()
        self._live = threading.Lock()

    def now(self) -> datetime:
        """The current UTC time, as the tails count it."""
        return self._now()

    def cached(self, provider: str, code: str, since: datetime | None) -> Tail | None:
        """
        A station's tail in memory that may be served, without asking (`get`).

        Parameters
        ----------
        provider, code : str
            The station's provider and code.
        since : datetime or None
            The newest stored hour of the station; None when none is stored.

        Returns
        -------
        Tail or None
            The tail asked less than `TAIL_TTL_S` ago that reaches ``since`` (a failed
            one for `TAIL_RETRY_S`); None when it must be asked.
        """
        with self._state:
            return self._fresh((provider, code), since)

    def get(self, provider: str, code: str, since: datetime | None) -> Tail:
        """
        A station's tail: from memory (`cached`), else asked of its provider.

        A request of a station that is being asked waits for that request's answer;
        any other request waits for the one live request of the server.

        Parameters
        ----------
        provider, code : str
            The station's provider and code.
        since : datetime or None
            The newest stored hour of the station; None when none is stored, which
            asks `TAIL_HOURS` back.

        Returns
        -------
        Tail
            Its hours after ``since``, or the error of its request beside the hours
            of the one before (none of them on a server for the public).
        """
        key = (provider, code)
        with self._state:
            while (found := self._fresh(key, since)) is None and key in self._asking:
                self._state.wait()
            if found is not None:
                return found
            self._asking.add(key)
            known = self._tails.get(key)
        try:
            tail = self._ask(provider, code, since, None if known is None else known[1])
            with self._state:
                self._tails[key] = (self._clock(), tail)
                self._tails.move_to_end(key)
                while len(self._tails) > self._stations:
                    self._tails.popitem(last=False)
            return tail
        finally:
            with self._state:
                self._asking.discard(key)
                self._state.notify_all()

    def _fresh(self, key: tuple[str, str], since: datetime | None) -> Tail | None:
        """The station's tail in memory that may be served; the caller holds the lock."""
        hit = self._tails.get(key)
        if hit is None:
            return None
        asked, tail = hit
        age = self._clock() - asked
        if tail.error is not None:
            fresh = age < TAIL_RETRY_S
        else:
            fresh = age < TAIL_TTL_S and tail.covers(since)
        if not fresh:
            return None
        self._tails.move_to_end(key)
        return tail

    def _ask(
        self, provider: str, code: str, since: datetime | None, known: Tail | None
    ) -> Tail:
        """Ask the provider for the station's tail, one request of the server at a time."""
        with self._live:
            now = self._now()
            hours = tail_asked(since, now)
            began = time.perf_counter()
            try:
                answers = self._fetch(provider, code, hours)
                start, values = _columns(tail_hours(answers, code), since)
            except Exception as exc:
                log_tail(self._log, provider, time.perf_counter() - began, error=exc)
                if not isinstance(exc, ObserwatorError):
                    raise
                serial = next(_SERIALS)
                if known is not None and known.start is not None and not self._public():
                    return replace(known, error=exc, serial=serial)
                return Tail(asked_at=now, hours=hours, error=exc, serial=serial)
            seconds = time.perf_counter() - began
        given = sum(
            not math.isnan(value) for column in values.values() for value in column
        )
        log_tail(self._log, provider, seconds, hours=given)
        fetched = iso_utc(self._now())
        return Tail(start, values, now, hours, fetched, None, next(_SERIALS))
