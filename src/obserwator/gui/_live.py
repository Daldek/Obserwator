"""
Live data through the server only, kept in memory, never in a root (ADR-013 D6).

Every answer of a provider's current data the server fetches also goes, as it came, to
the capture spool of ``state_dir`` (``<state_dir>/obserwator/captures``, ADR-030 D7):
the library's fetchers and the providers' adapters hand it on (`obserwator.captures`),
so ``store sync`` of the capture datasets seals it into the raw root later; the GUI
writes no root. A spool that cannot be written is one warning record, and the answer
is served all the same.

- Snapshots of IMGW-PIB's current data (`fetch_hydro_states`, `fetch_hydro_current`,
  `fetch_meteo_current`, `fetch_synop`; `CurrentData` over `Snapshots`): each fetched
  on demand at most once per 10 minutes, one request per source at a time (single
  flight), with the library's timeout, the sources of one request at the same time.
  An expired snapshot is served while its refresh runs in the background; only a
  source that never answered makes a request wait. A failed refresh keeps the last
  snapshot, shown with its time, and the next try waits a minute. On a server for the
  public it is kept for an hour after the source was asked (`CURRENT_KEPT_S`): then it
  is dropped and a request waits, or gets the error.
- PMAXTP of a point (`fetch_pmaxtp`; `Pmaxtp` over `PointCache`): per method and point
  at the four decimals of IMGW-PIB's address, 24 hours, at most 1,000 points, one live
  request at a time. A point not in memory is read from the raw root or the answers kept
  on disk (`obserwator._pmaxtp_kept`, ADR-058); one that is in neither is a new one, asked
  of IMGW-PIB: at most ``pmaxtp_limit`` of one
  client and ``pmaxtp_total_limit`` of all in ``request_window`` seconds, at most
  `PMAXTP_WAITING` waiting for the live request, and a point that failed is not asked
  again for a minute (an old kept answer served in its place included); past a bound the
  answer is ``rate_limited``.
- The live tail of a station's chart in „teraz” (ADR-030's step O6) is
  `obserwator.store.live_tail.LiveTail`, which the command ``series subdaily`` reads too.

Every request to a provider is one app record ``upstream_fetch`` (`log_fetch`,
`log_tail`): its source, duration, outcome and error code, never a client's address.

The page itself never calls a provider: it asks this server.

`Snapshots` and `PointCache` are also the caches of ``obserwator server`` in its public
mode (``api_public``, ADR-044): its network commands are answered from them, never by
one request to a provider per request of a client (`obserwator.api.public`).
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Mapping, Sized
from dataclasses import dataclass, field, replace
from functools import partial
from typing import TYPE_CHECKING, Any, Literal, Protocol

import obserwator
from obserwator import _pmaxtp_kept
from obserwator._jsonable import utc_now
from obserwator.datasets import get_provider, providers
from obserwator.exceptions import ObserwatorError
from obserwator.gui._traffic import RateLimit
from obserwator.messages import message
from obserwator.store.live_tail import upstream_record
from obserwator.store.types import StationFeature

if TYPE_CHECKING:
    from obserwator.models import PMaXTPResult
    from obserwator.nogat_logging import ServerLog

_LOG = logging.getLogger(__name__)


CURRENT_TTL_S = 600.0
"""How long a snapshot of IMGW-PIB's current data is served before it is fetched again."""
CURRENT_KEPT_S = 3600.0
"""The longest a server for the public serves a snapshot after it asked for it."""
CURRENT_RETRY_S = 60.0
"""How long a failed fetch keeps further requests from asking IMGW-PIB again."""
PMAXTP_TTL_S = 86400.0
"""How long PMAXTP of a point is served from memory."""
PMAXTP_ENTRIES = 1000
"""How many points of PMAXTP stay in memory."""
PMAXTP_RETRY_S = CURRENT_RETRY_S
"""How long a point that failed is answered with its error before it is asked again."""
PMAXTP_WAITING = 16
"""How many new points may wait for the one live request."""
PMAXTP_BUSY_S = 5
"""The ``Retry-After`` of a new point that finds `PMAXTP_WAITING` waiting."""
PMAXTP_METHODS = ("POT", "AMP")
PmaxtpMethod = Literal["POT", "AMP"]
_SERIALS = itertools.count(1)
"""The serial numbers of the snapshots of the process, each new one the next."""


def log_fetch(
    log: ServerLog | None,
    source: str,
    seconds: float,
    *,
    records: int | None = None,
    error: BaseException | None = None,
) -> None:
    """
    One app record of a request to IMGW-PIB: its source, duration, outcome, error code.

    ``info`` for an answer, ``warning`` for an `ObserwatorError` (IMGW-PIB failed or
    refused; its code), ``error`` with the trace for any other exception (a defect of
    this program, code ``internal_error``). Never a client's address or a point.

    Parameters
    ----------
    log : ServerLog or None
        The server's logs (``nogat-log/1``); None logs through `logging`, for a host
        that mounts the app with its own logs.
    source : str
        ``states``, ``hydro``, ``meteo``, ``synop`` or ``pmaxtp``.
    seconds : float
        How long the request took.
    records : int or None, optional
        The records of an answer of current data; None for PMAXTP.
    error : BaseException or None, optional
        Why the request failed; None when it answered.
    """
    duration_ms = round(seconds * 1000)
    if error is not None:
        text = message(
            "gui.server.upstream_failed",
            source=source,
            duration_ms=duration_ms,
            code=error.code if isinstance(error, ObserwatorError) else "internal_error",
            reason=str(error),
        )
    elif records is None:
        text = message("gui.server.upstream_ok", source=source, duration_ms=duration_ms)
    else:
        text = message(
            "gui.server.upstream_records",
            source=source,
            duration_ms=duration_ms,
            records=records,
        )
    upstream_record(log, text, error)


class FetchRecord(Protocol):
    """
    One app record of a request to a provider: `log_fetch`, or a server's own.

    Called with the server's logs, the source's name, the request's duration, and the
    records of an answer (None without a count) or the error of a failure.
    """

    def __call__(
        self,
        log: ServerLog | None,
        source: str,
        seconds: float,
        *,
        records: int | None = None,
        error: BaseException | None = None,
    ) -> None: ...


@dataclass(frozen=True)
class Snapshot[T]:
    """
    The last answer of one source of current data, in memory only.

    Attributes
    ----------
    items : T or None
        What the source answered (`CurrentData`: the records by station code; a public
        REST server: the envelope of a command); None before the first answer and,
        on a server for the public, after `CURRENT_KEPT_S` without a new one.
    fetched_at : str or None
        When they were fetched (UTC, ISO 8601 with ``Z``).
    error : ObserwatorError or None
        Why the last attempt failed; None when it answered.
    serial : int
        Unique in the process for each answer or failure of a source (0 before the
        first): an answer made from the same serials is the same (its ETag).
    fresh_until : float or None
        Until when, on the clock of its `Snapshots`, the answer is served without being
        asked again (its time of asking and `CURRENT_TTL_S`); None before the first.
    """

    items: T | None = None
    fetched_at: str | None = None
    error: ObserwatorError | None = None
    serial: int = 0
    fresh_until: float | None = None


@dataclass
class _Source[T]:
    """One source: its function, its last snapshot, when it answered and was asked."""

    fetch: Callable[[], T]
    snapshot: Snapshot[T] = field(default_factory=Snapshot)
    ok_at: float = -1e18
    tried_at: float = -1e18
    running: threading.Event | None = None
    """Set when the refresh that runs ends; None while none runs."""


def _never() -> bool:
    """A server that is not for the public."""
    return False


def _in_thread(run: Callable[[], None]) -> None:
    """Run ``run`` in a daemon thread, which a stop of the server does not wait for."""
    threading.Thread(target=run, name="obserwator-current", daemon=True).start()


def _size(answer: object) -> int | None:
    """The records of an answer for its log record: its length, None without one."""
    return len(answer) if isinstance(answer, Sized) else None


CURRENT_PROVIDER = next(item.id for item in providers() if item.adapter.current)
"""The provider of the current measurements view: the only live data the GUI serves."""
SOURCES: Mapping[str, Callable[[], Any]] = get_provider(
    CURRENT_PROVIDER
).adapter.current
"""The sources of current data by the name the API gives them (its adapter's, ADR-029)."""


class Snapshots[T]:
    """
    The answers of sources of current data, each asked at most once per `CURRENT_TTL_S`.

    A source is a function without arguments under a name: the GUI's are given when it
    starts (`CurrentData`), a public REST server adds one per command and the options of
    its whole answer as it is first asked (`add`, `obserwator.api.public`). Its answer
    is kept in memory only, one request per source at a time (single flight).

    Parameters
    ----------
    sources : Mapping of str to callable, optional
        The sources known from the start, by name.
    clock : callable, optional
        Monotonic time in seconds.
    log : ServerLog or None, optional
        Where each request is logged (``record``).
    start : callable, optional
        Runs a refresh in the background: a daemon thread by default.
    record : callable, optional
        Logs one request (`FetchRecord`): `log_fetch` by default, IMGW-PIB's words.
    count : callable, optional
        The records of an answer for its log record: its length by default.
    public : callable, optional
        Whether the answers go out to anybody, asked per request: then no snapshot is
        served longer than `CURRENT_KEPT_S` after its source was asked. False by
        default: the last snapshot stays until a newer one.
    """

    def __init__(
        self,
        sources: Mapping[str, Callable[[], T]] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        log: ServerLog | None = None,
        start: Callable[[Callable[[], None]], None] = _in_thread,
        record: FetchRecord = log_fetch,
        count: Callable[[T], int | None] = _size,
        public: Callable[[], bool] = _never,
    ) -> None:
        self._sources = {
            name: _Source(fetch) for name, fetch in (sources or {}).items()
        }
        self._clock = clock
        self._log = log
        self._start = start
        self._record = record
        self._count = count
        self._public = public
        self._lock = threading.Lock()

    def add(self, name: str, fetch: Callable[[], T]) -> None:
        """
        A source asked by its name from now on; a name already known keeps its function.

        Parameters
        ----------
        name : str
            The source's name: one name, one answer (its options are fixed).
        fetch : callable
            Asks the source and returns its whole answer.
        """
        with self._lock:
            self._sources.setdefault(name, _Source(fetch))

    def get(self, name: str) -> Snapshot[T]:
        """
        One source, as `get_many` gives it.

        Parameters
        ----------
        name : str
            A source's name: ``states``, ``hydro``, ``meteo`` or ``synop`` of the GUI.

        Returns
        -------
        Snapshot
            The last successful answer and the error of the last attempt.
        """
        return self.get_many((name,))[name]

    def get_many(self, names: Iterable[str]) -> dict[str, Snapshot[T]]:
        """
        Sources, each fetched at most once per `CURRENT_TTL_S`, all at the same time.

        A source whose snapshot expired starts its refresh in the background (one at a
        time, the next try a `CURRENT_RETRY_S` after a failure) and gives its last
        snapshot at once; only a source without an answer to serve is waited for: one
        that never answered or, on a server for the public, not for `CURRENT_KEPT_S`.

        Parameters
        ----------
        names : iterable of str
            Names of known sources (given at start or by `add`).

        Returns
        -------
        dict of str to Snapshot
            Per name the last successful answer (``items`` None without one to serve)
            and the error of the last attempt.
        """
        names = tuple(names)
        public = self._public()
        started: list[Callable[[], None]] = []
        waits: list[threading.Event] = []
        with self._lock:
            now = self._clock()
            for name in names:
                source = self._sources[name]
                if (
                    public
                    and source.snapshot.items is not None
                    and now - source.ok_at >= CURRENT_KEPT_S
                ):
                    # Another answer than before: a serial of its own (its ETag).
                    source.snapshot = Snapshot(
                        error=source.snapshot.error, serial=next(_SERIALS)
                    )
                if source.running is None and self._due(source, now):
                    source.tried_at = now
                    source.running = threading.Event()
                    started.append(
                        partial(self._refresh, name, source, source.running, now)
                    )
                if source.running is not None and source.snapshot.items is None:
                    waits.append(source.running)
        for run in started:
            self._start(run)
        for done in waits:
            done.wait()
        with self._lock:
            return {name: self._sources[name].snapshot for name in names}

    def remaining(self, snapshot: Snapshot[T]) -> float:
        """
        How long a snapshot is still served without being asked again [s].

        Parameters
        ----------
        snapshot : Snapshot
            A snapshot of this object's sources.

        Returns
        -------
        float
            From 0 (expired, or never answered) to `CURRENT_TTL_S`.
        """
        if snapshot.fresh_until is None:
            return 0.0
        return min(CURRENT_TTL_S, max(0.0, snapshot.fresh_until - self._clock()))

    @staticmethod
    def _due(source: _Source[T], now: float) -> bool:
        fresh = source.snapshot.items is not None and now - source.ok_at < CURRENT_TTL_S
        return not fresh and now - source.tried_at >= CURRENT_RETRY_S

    def _refresh(
        self, name: str, source: _Source[T], done: threading.Event, asked_at: float
    ) -> None:
        """Fetch one source and keep its answer, or its error beside the last one."""
        began = time.perf_counter()
        try:
            answer = source.fetch()
        except Exception as exc:
            # The provider failed (an ObserwatorError, kept beside the last answer) or
            # this program did (logged with its trace): the last answer stays.
            self._record(self._log, name, time.perf_counter() - began, error=exc)
            if isinstance(exc, ObserwatorError):
                with self._lock:
                    source.snapshot = replace(
                        source.snapshot, error=exc, serial=next(_SERIALS)
                    )
        else:
            self._record(
                self._log,
                name,
                time.perf_counter() - began,
                records=self._count(answer),
            )
            with self._lock:
                source.snapshot = Snapshot(
                    answer,
                    utc_now(),
                    serial=next(_SERIALS),
                    fresh_until=asked_at + CURRENT_TTL_S,
                )
                source.ok_at = asked_at
        finally:
            with self._lock:
                source.running = None
            done.set()


Records = Mapping[str, dict[str, Any]]
"""The records of a source of IMGW-PIB's current data by station code, as JSON."""


def _by_code(fetch: Callable[[], Iterable[Any]]) -> Records:
    """The records of a source by station code (each with ``station_code``, ``model_dump``)."""
    return {
        str(record.station_code): record.model_dump(mode="json") for record in fetch()
    }


class CurrentData(Snapshots[Records]):
    """
    The snapshots of IMGW-PIB's current data (`Snapshots`): records by station code.

    Parameters
    ----------
    sources : Mapping of str to callable, optional
        A function per source returning its records (each with ``station_code`` and
        ``model_dump``); the library's fetchers by default, recorded answers in tests.
    clock : callable, optional
        Monotonic time in seconds.
    log : ServerLog or None, optional
        Where each request to IMGW-PIB is logged (`log_fetch`).
    start : callable, optional
        Runs a refresh in the background: a daemon thread by default.
    public : callable, optional
        Whether the GUI is public (`Snapshots`).
    """

    def __init__(
        self,
        sources: Mapping[str, Callable[[], Any]] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        log: ServerLog | None = None,
        start: Callable[[Callable[[], None]], None] = _in_thread,
        public: Callable[[], bool] = _never,
    ) -> None:
        super().__init__(
            {
                name: partial(_by_code, fetch)
                for name, fetch in (sources or SOURCES).items()
            },
            clock=clock,
            log=log,
            start=start,
            public=public,
        )


_STROKES = str.maketrans({0x141: "L"})
"""The letter L with a stroke, which Unicode does not decompose, as a plain L."""


def fold(text: str) -> str:
    """Upper case without diacritics, for comparing station names."""
    decomposed = unicodedata.normalize("NFKD", text.upper().translate(_STROKES))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def synop_indices(features: Mapping[str, StationFeature]) -> dict[str, str]:
    """
    The WMO index of each synoptic station of IMGW-PIB's catalog, by its code.

    ``current synop`` names stations by their WMO index ``12NNN``; in IMGW-PIB's
    catalog a synoptic station's code is ``3PPLL0NNN`` (Kraków-Balice 350190566 is
    12566). A code is paired only when no other meteorological code of the catalog ends
    in the same ``0NNN``, and a report is shown only when its station's name begins the
    catalog's name (`synop_record`).
    """
    endings: dict[str, list[str]] = {}
    for code, feature in features.items():
        meteo = (
            feature.provider == CURRENT_PROVIDER
            and feature.properties.get("kind") == "meteo"
        )
        if meteo and len(code) == 9 and code[0] == "3" and code[5] == "0":
            endings.setdefault(code[6:], []).append(code)
    return {
        codes[0]: f"12{ending}" for ending, codes in endings.items() if len(codes) == 1
    }


def synop_record(
    code: str,
    feature: StationFeature,
    indices: Mapping[str, str],
    synop: Snapshot[Records],
) -> dict[str, Any] | None:
    """The synoptic report of a catalog station, when its pairing holds by name."""
    index = indices.get(code)
    record = (synop.items or {}).get(index) if index else None
    if record is None:
        return None
    first = fold(str(record.get("station_name") or "")).replace("-", " ").split()
    name = fold(str(feature.properties.get("name") or ""))
    return record if first and name.startswith(first[0]) else None


def hydro_points(
    states: Snapshot[Records], hydro: Snapshot[Records]
) -> list[dict[str, Any]]:
    """Every hydrological station of either snapshot: its water state and latest values."""
    by_state = states.items or {}
    by_values = hydro.items or {}
    rows = []
    for code in dict.fromkeys([*by_state, *by_values]):
        state = by_state.get(code) or {}
        record = by_values.get(code) or {}
        lat = (
            state.get("latitude")
            if state.get("latitude") is not None
            else record.get("latitude")
        )
        lon = (
            state.get("longitude")
            if state.get("longitude") is not None
            else record.get("longitude")
        )
        if lat is None or lon is None:
            continue
        rows.append(
            {
                "code": code,
                "name": record.get("station_name") or state.get("name"),
                "river": record.get("river") or state.get("river"),
                "lat": lat,
                "lon": lon,
                "state": state.get("water_state"),
                "h": record.get("water_level_cm"),
                "h_at": record.get("water_level_date"),
                "q": record.get("flow_m3s"),
                "q_at": record.get("flow_date"),
                "q_stale": record.get("flow_stale"),
                "t": record.get("water_temp_c"),
                "t_at": record.get("water_temp_date"),
            }
        )
    return rows


def meteo_points(meteo: Snapshot[Records]) -> list[dict[str, Any]]:
    """Every automatic meteorological station of the snapshot with its latest values."""
    return [
        {
            "code": code,
            "name": record.get("station_name"),
            "lat": record.get("latitude"),
            "lon": record.get("longitude"),
            "p10": record.get("precipitation_10min_mm"),
            "p10_at": record.get("precipitation_10min_date"),
            "t": record.get("air_temp_c"),
            "t_at": record.get("air_temp_date"),
            "wind": record.get("wind_speed_ms"),
            "wind_at": record.get("wind_speed_date"),
            "rh": record.get("humidity_percent"),
            "rh_at": record.get("humidity_date"),
        }
        for code, record in (meteo.items or {}).items()
        if record.get("latitude") is not None and record.get("longitude") is not None
    ]


@dataclass(frozen=True)
class Kept[T]:
    """
    An answer a `PointCache` keeps.

    Attributes
    ----------
    value : T
        The answer.
    fetched_at : str
        When it was fetched (UTC, ISO 8601 with ``Z``).
    serial : int
        Unique in the process for each answer (its ETag).
    fresh_until : float
        Until when, on the clock of its cache, it is served.
    """

    value: T
    fetched_at: str
    serial: int
    fresh_until: float


class PointCache[T]:
    """
    Answers per key kept in memory for `PMAXTP_TTL_S` (a day): PMAXTP of points.

    At most `PMAXTP_ENTRIES` answers stay, the least recently served going first, and
    one live request runs at a time for the whole cache. The GUI keeps its documents of
    PMAXTP here (`Pmaxtp`), a public REST server the envelopes of ``pmaxtp fetch``
    (`obserwator.api.public`). An error of the source is kept for `PMAXTP_RETRY_S`, and
    so is an old answer given in its place (``stands_in``). The keys whose answer is
    neither here nor near (``near`` of `get`), the new ones, are bounded.

    Parameters
    ----------
    limit, total, window : int, optional
        At most ``limit`` new keys of one client and ``total`` of all clients in
        ``window`` seconds.
    clock : callable, optional
        Monotonic time in seconds.
    log : ServerLog or None, optional
        Where each request is logged (``record``), without its key.
    record : callable, optional
        Logs one request (`FetchRecord`): `log_fetch` by default, IMGW-PIB's words.
    source : str, optional
        The source's name in the log records.
    stands_in : callable, optional
        Whether an answer of ``fetch`` is an old one given because the source did not
        answer: logged as a failed request. None is, by default.
    """

    def __init__(
        self,
        *,
        limit: int = 30,
        total: int = 120,
        window: int = 60,
        clock: Callable[[], float] = time.monotonic,
        log: ServerLog | None = None,
        record: FetchRecord = log_fetch,
        source: str = "pmaxtp",
        stands_in: Callable[[T], bool] = lambda value: False,
    ) -> None:
        self._stands_in = stands_in
        self._clock = clock
        self._log = log
        self._record = record
        self._source = source
        self._points: OrderedDict[Hashable, Kept[T]] = OrderedDict()
        self._failed: OrderedDict[Hashable, tuple[float, ObserwatorError]] = (
            OrderedDict()
        )
        self._cache = threading.Lock()
        self._live = threading.Lock()
        self._waiting = 0
        self._clients = RateLimit(limit=limit, window=window, monotonic=clock)
        self._total = RateLimit(limit=total, window=window, monotonic=clock)

    def _hit(self, key: Hashable) -> Kept[T] | None:
        """The answer kept of a key, or None; the error of one that failed just now."""
        with self._cache:
            hit = self._points.get(key)
            if hit is not None and self._clock() < hit.fresh_until:
                self._points.move_to_end(key)
                return hit
            failed = self._failed.get(key)
            if failed is None or self._clock() >= failed[0]:
                return None
            error = failed[1]
        raise ObserwatorError(
            error.detail, code=error.code, details=error.details, hint=error.hint
        )

    def _admit(self, client: str) -> None:
        """Take a place among the new keys that wait, or refuse with ``rate_limited``."""
        wait, reason = None, "pmaxtp_busy"
        with self._cache:
            if self._waiting >= PMAXTP_WAITING:
                wait = PMAXTP_BUSY_S
            else:
                wait = self._clients.admit(client) or self._total.admit("")
                reason = "pmaxtp_limit"
            if wait is None:
                self._waiting += 1
                return
        raise ObserwatorError(
            message("gui.errors.pmaxtp_limit", seconds=wait),
            code="rate_limited",
            details={"reason": reason, "retry_after": wait},
        )

    def get(
        self,
        key: Hashable,
        fetch: Callable[[], T],
        *,
        client: str = "",
        near: Callable[[], T | None] = lambda: None,
    ) -> Kept[T]:
        """
        The answer of a key: from memory, else ``near``, else asked by ``fetch``.

        Parameters
        ----------
        key : hashable
            What the answer is of (PMAXTP: the method and the point at four decimals).
        fetch : callable
            Asks the source; called only when the key has no answer served.
        client : str, optional
            Who asks: the client's address, whose new keys are counted.
        near : callable, optional
            The answer of a key that needs no request to the source (PMAXTP's store and
            kept answers), or None; it is not counted.

        Returns
        -------
        Kept
            The answer with its time, serial and life.

        Raises
        ------
        ObserwatorError
            When the source refuses or does not answer, or did so within
            `PMAXTP_RETRY_S`; ``rate_limited`` (``details.retry_after``) for a new key
            past the bounds.
        """
        found = self._hit(key)
        if found is not None:
            return found
        found = self._near(key, near)
        if found is not None:
            return found
        self._admit(client)
        asked = False
        try:
            with self._live:
                # The request waited for may have brought this answer.
                found = self._hit(key) or self._near(key, near)
                if found is not None:
                    return found
                asked = True
                kept = self._ask(key, fetch)
        finally:
            with self._cache:
                self._waiting -= 1
            if not asked:
                self._clients.give_back(client)
                self._total.give_back("")
        return self._remember(key, kept)

    def _near(self, key: Hashable, near: Callable[[], T | None]) -> Kept[T] | None:
        value = near()
        if value is None:
            return None
        return self._remember(key, self._made(value, PMAXTP_TTL_S))

    def _made(self, value: T, life: float) -> Kept[T]:
        return Kept(value, utc_now(), next(_SERIALS), self._clock() + life)

    def _remember(self, key: Hashable, kept: Kept[T]) -> Kept[T]:
        with self._cache:
            self._failed.pop(key, None)
            self._points[key] = kept
            self._points.move_to_end(key)
            while len(self._points) > PMAXTP_ENTRIES:
                self._points.popitem(last=False)
        return kept

    def _ask(self, key: Hashable, fetch: Callable[[], T]) -> Kept[T]:
        """One request to the source, logged; its error kept for `PMAXTP_RETRY_S`."""
        began = time.perf_counter()
        try:
            value = fetch()
        except ObserwatorError as exc:
            seconds = time.perf_counter() - began
            self._record(self._log, self._source, seconds, error=exc)
            with self._cache:
                self._failed[key] = (self._clock() + PMAXTP_RETRY_S, exc)
                self._failed.move_to_end(key)
                while len(self._failed) > PMAXTP_ENTRIES:
                    self._failed.popitem(last=False)
            raise
        seconds = time.perf_counter() - began
        if self._stands_in(value):
            failure = ObserwatorError(
                message("gui.errors.pmaxtp_stood_in"), code="source_unavailable"
            )
            self._record(self._log, self._source, seconds, error=failure)
            return self._made(value, PMAXTP_RETRY_S)
        self._record(self._log, self._source, seconds)
        return self._made(value, PMAXTP_TTL_S)

    def remaining(self, kept: Kept[T]) -> float:
        """How long an answer is still served [s]: from 0 to `PMAXTP_TTL_S`."""
        return min(PMAXTP_TTL_S, max(0.0, kept.fresh_until - self._clock()))


class Pmaxtp:
    """
    PMAXTP of points, kept in memory for a day (`PointCache`).

    A point not in memory comes from the raw root or the answers kept on disk
    (`obserwator._pmaxtp_kept.near`) before IMGW-PIB is asked.

    Parameters
    ----------
    fetch : callable, optional
        ``fetch(latitude, longitude, method=…)`` returning a `PMaxTPResult`;
        `obserwator.fetch_pmaxtp` by default, a recorded answer in tests.
    clock : callable, optional
        Monotonic time in seconds.
    log : ServerLog or None, optional
        Where each request to IMGW-PIB is logged (`log_fetch`), without the point.
    limit, total, window : int, optional
        The new points of one client and of all in ``window`` seconds (`PointCache`).
    """

    def __init__(
        self,
        fetch: Callable[..., Any] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        log: ServerLog | None = None,
        limit: int = 30,
        total: int = 120,
        window: int = 60,
    ) -> None:
        self._fetch = fetch or obserwator.fetch_pmaxtp
        self._points: PointCache[dict[str, Any]] = PointCache(
            limit=limit,
            total=total,
            window=window,
            clock=clock,
            log=log,
            stands_in=lambda document: bool(document["stale"]),
        )

    def get(
        self,
        method: PmaxtpMethod,
        latitude: float,
        longitude: float,
        *,
        client: str = "",
    ) -> dict[str, Any]:
        """
        PMAXTP of a point: the three tables (``ks``, ``sg``, ``rb``) and their axes.

        Parameters
        ----------
        method : {"POT", "AMP"}
            The method of the PMAXTP model.
        latitude, longitude : float
            The point, rounded to the four decimals of IMGW-PIB's address.
        client : str, optional
            Who asks: the client's address, whose new points are counted.

        Returns
        -------
        dict
            ``method``, ``latitude``, ``longitude``, ``durations`` [min],
            ``probabilities`` [%], ``data`` (the tables of the answer),
            ``edition`` (of the atlas), ``fetched_at``, ``source`` (``live``, ``kept``
            or ``store``), ``stale`` (an old kept answer, since IMGW-PIB did not
            answer), ``source_url`` (IMGW-PIB's own answer) and the equivalent
            ``command`` line.

        Raises
        ------
        ObserwatorError
            When IMGW-PIB refuses the point or does not answer; ``rate_limited`` for a
            new point past the bounds (`PointCache`).
        """
        key = (method, f"{latitude:.4f}", f"{longitude:.4f}")

        def near() -> dict[str, Any] | None:
            found = _pmaxtp_kept.near(latitude, longitude, method)
            if found is None:
                return None
            return self._document(found, method, latitude, longitude)

        def fetch() -> dict[str, Any]:
            result = self._fetch(latitude, longitude, method=method)
            return self._document(result, method, latitude, longitude)

        return self._points.get(key, fetch, client=client, near=near).value

    @staticmethod
    def _document(
        result: PMaXTPResult, method: PmaxtpMethod, latitude: float, longitude: float
    ) -> dict[str, Any]:
        """The GUI's document of PMAXTP of a point."""
        data = result.data.model_dump(mode="json")
        first: dict[str, Any] = next(iter(data["ks"].values()), {})
        return {
            "method": method,
            "latitude": latitude,
            "longitude": longitude,
            "durations": sorted(data["ks"], key=float),
            "probabilities": sorted(first, key=float),
            "data": {name: data[name] for name in ("ks", "sg", "rb")},
            "unit": "mm",
            "edition": result.edition,
            "fetched_at": result.fetched_at,
            "source": result.source,
            "stale": _pmaxtp_kept.stands_in(result),
            "source_url": obserwator.build_pmaxtp_url(
                latitude, longitude, method=method
            ),
            "command": obserwator.format_command(
                "pmaxtp fetch",
                options={
                    "latitude": latitude,
                    "longitude": longitude,
                    "method": method,
                },
            ),
        }


# --- the live tail of a station's chart in „teraz” (ADR-030's step O6) -----------------
