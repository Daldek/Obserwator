"""
The server's own cache of the commands that ask a provider, and the public modes' bounds.

`LiveCache` answers every ``GET`` command that asks a provider by itself (``network``),
in every mode of the server, never by one request to a provider per request of a client
(Nogat AGI-6.8). It is Tuga's `ProviderCache`; `KEPT_S` declares how long each form of an
answer is kept, counted from the request to the provider:

- ``current *`` and ``current read``: a snapshot of the whole answer of their source,
  asked again after `CURRENT_TTL_S`, an older one served while its refresh runs and, with
  the notice `KEPT_NOTICE`, while the provider fails, for an hour at most. A request that
  finds none, the first of a server or after an hour without one, waits `FIRST_WAIT_S`,
  then is ``store_unavailable`` (``details.reason`` ``reading``) with ``Retry-After``
  while the reading goes on: ČHMÚ's is a file per station. It is narrowed
  to the request's options as the provider would narrow it. The OGC API's ``latest-*``
  collections read the same snapshots (`obserwator.api.ogcapi`);
- one station of them, or one kind of warnings, asked for by name: the provider's own
  answer, 10 minutes;
- ``stations find`` with ``source=live``: a day;
- ``pmaxtp fetch``: a day, before the raw root and the answers kept on disk
  (`obserwator._pmaxtp_kept`, ADR-058).

``store sync --check`` compares a store with its provider now, so nothing of it is kept.

A server whose answers go out to anybody serves a front (`obserwator.api.front`,
ADR-062), or has the deprecated public mode ``OBSERWATOR_API_PUBLIC=true``
(``[obserwator] api_public``, read on every request; ADR-044), which 4.0.0 removes. There:

- `PublicMode`, an ASGI middleware, the public mode's alone, since the front's layer has
  its own limit and refusals: ``request_limit`` requests of one client address in
  ``request_window`` seconds, over it ``429`` ``rate_limited`` with ``Retry-After``;
  uvicorn takes the address from ``X-Forwarded-For`` only from the local proxy, and it
  stays in memory for the window only, in no log (DEV-15.10). ``/health`` and the three
  static files of the API page (`obserwator.api.api_docs`) are not counted. Every
  ``POST``, ``?check=true`` included, and ``/mcp`` are ``403`` ``forbidden``
  (``details.reason`` ``public_read_only``) before their body is read.
- `refuse`: ``stations find`` with ``source=live`` (its default) and ``store sync --check``
  are ``403`` ``forbidden`` (``public_live``); so is ``current read`` of a pair read per
  station only (`LiveCache.answer`).
- these parts are narrowed from the snapshot too, and ``pmaxtp fetch``
  answers of the point at the four decimals of IMGW-PIB's address, its new points bounded
  per client and for all.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING, Any, Final, cast

from anyio import from_thread
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send
from tuga import Provided, ProviderCache, RateLimiter

from obserwator import _pmaxtp_kept
from obserwator._jsonable import iso_utc
from obserwator.api import _current
from obserwator.api.api_docs import PAGE_FILES
from obserwator.api.errors import problem_response
from obserwator.api.front import front_keys, serves_public
from obserwator.captures import may_ask
from obserwator.commands import _envelope, run_command
from obserwator.config import settings
from obserwator.current import STATIONS_FAILED, no_values, of_station
from obserwator.exceptions import ObserwatorError
from obserwator.gui._live import (
    CURRENT_RETRY_S,
    CURRENT_TTL_S,
    PMAXTP_BUSY_S,
    PMAXTP_RETRY_S,
    PMAXTP_TTL_S,
    PMAXTP_WAITING,
)
from obserwator.gui._traffic import client_key
from obserwator.messages import message
from obserwator.models import PMaXTPResult
from obserwator.store.live_tail import upstream_record
from obserwator.store.types import CommandResult, Notice

if TYPE_CHECKING:
    from obserwator.nogat_logging import ServerLog

__all__ = ["KEPT_S", "LiveCache", "PublicMode", "log_upstream", "refuse"]

PUBLIC_PATHS_REFUSED = ("/mcp",)
"""Paths the public mode refuses whatever the method: the MCP server over HTTP."""

PUBLIC_PATHS_UNLIMITED = ("/health", *PAGE_FILES)
"""Paths outside the limit of each address (Nogat DEV-15.9): the uptime path (AGI-6.11)
and the API page's static files (AGI-6.12)."""


# --------------------------------------------------------------------------
# The middleware: the limit of each address, POST and /mcp refused
# --------------------------------------------------------------------------


class PublicMode:
    """
    ASGI middleware of the public mode: the limit of each address, every POST refused.

    `settings.api_public` is read on every request; without it every request passes, and
    so it does on a server with clients' keys, which `obserwator.api.front.Front` limits.
    The limit is ``request_limit`` requests of one address in ``request_window``
    seconds (`tuga.RateLimiter`), every request counted.

    Parameters
    ----------
    app : ASGIApp
        The wrapped app.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._rate: RateLimiter | None = None

    def _limit(self) -> RateLimiter:
        """The limit of the settings in force: a new window when they change."""
        wanted = (settings.request_limit, settings.request_window)
        rate = self._rate
        if rate is None or (rate.limit, rate.window) != wanted:
            rate = self._rate = RateLimiter(*wanted)
        return rate

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve one request: over the limit ``429``, a POST or ``/mcp`` ``403``."""
        if (
            scope["type"] != "http"
            or not settings.api_public
            or front_keys() is not None
        ):
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        root: str = scope.get("root_path", "")
        relative = path[len(root) :] if root and path.startswith(root) else path
        if relative in PUBLIC_PATHS_UNLIMITED:
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        wait = self._limit().wait(client_key(str(client[0])) if client else "")
        request = Request(scope)
        if wait:
            refused = problem_response(
                request,
                "rate_limited",
                message("api.rate_limited", seconds=wait),
                {"retry_after": wait},
                headers={"Retry-After": str(wait)},
            )
            await refused(scope, receive, send)
            return
        method: str = scope["method"]
        if method == "POST" or any(
            relative == refused or relative.startswith(f"{refused}/")
            for refused in PUBLIC_PATHS_REFUSED
        ):
            answer = problem_response(
                request,
                "forbidden",
                message("api.public_read_only", method=method, path=path),
                {"reason": "public_read_only"},
            )
            await answer(scope, receive, send)
            return
        await self.app(scope, receive, send)


def refuse(command: str, options: Mapping[str, object]) -> None:
    """
    On a server for the public, refuse a command that asks a provider on every request.

    ``stations find`` without ``source=store`` and ``store sync --check`` are ``forbidden``
    (``details.reason`` ``public_live``) before the server's root is looked up.

    Parameters
    ----------
    command : str
        The catalog command of the request.
    options : Mapping of str to object
        Its options as the request gives them.

    Raises
    ------
    ObserwatorError
        ``forbidden`` with ``details.reason`` ``public_live``.
    """
    if not serves_public():
        return
    if command == "stations find":
        source = options.get("source")
        if isinstance(source, str) and source.strip() == "store":
            return
        raise ObserwatorError(
            message("api.public_live", command=command),
            code="forbidden",
            details={"reason": "public_live", "option": "source"},
            hint=message("api.public_hint_store"),
        )
    if command == "store check":
        raise ObserwatorError(
            message("api.public_live", command=command),
            code="forbidden",
            details={"reason": "public_live"},
        )


# --------------------------------------------------------------------------
# The cache of the network commands
# --------------------------------------------------------------------------


def log_upstream(
    log: ServerLog | None,
    source: str,
    seconds: float,
    *,
    records: int | None = None,
    error: BaseException | None = None,
) -> None:
    """
    One app record of a request of the server's cache to a provider (`FetchRecord`).

    Its source (the command and the options of its whole answer), duration, outcome
    and error code; never a client's address, a station or a point.
    """
    duration_ms = round(seconds * 1000)
    if error is not None:
        text = message(
            "api.upstream_failed",
            source=source,
            duration_ms=duration_ms,
            code=error.code if isinstance(error, ObserwatorError) else "internal_error",
            reason=str(error),
        )
    elif records is None:
        text = message("api.upstream_ok", source=source, duration_ms=duration_ms)
    else:
        text = message(
            "api.upstream_records",
            source=source,
            duration_ms=duration_ms,
            records=records,
        )
    upstream_record(log, text, error)


def _records(envelope: CommandResult[object]) -> int | None:
    """The records of a cached answer for its log record: items, or a reading's rows."""
    result = envelope.result
    if isinstance(result, tuple):
        return len(result)
    rows = getattr(result, "rows", None)
    return len(rows) if isinstance(rows, tuple) else None


Narrow = Callable[[Mapping[str, object], Any], object]


@dataclass(frozen=True)
class _Live:
    """How a command is answered from a snapshot: its source and the narrowing."""

    source: Callable[[Mapping[str, object]], tuple[str, dict[str, object]]]
    narrow: Narrow
    asks: str = "station"
    """The option by which a provider gives a part of its answer when asked for it."""


def _whole(
    command: str,
) -> Callable[[Mapping[str, object]], tuple[str, dict[str, object]]]:
    """The source of a command whose whole answer takes no option."""
    return lambda options: (command, {})


def _warnings_source(options: Mapping[str, object]) -> tuple[str, dict[str, object]]:
    """Both kinds in one answer, or the kinds this server may ask (ADR-079)."""
    command, public = "current warnings", serves_public()
    asked = [
        kind
        for kind in ("hydro", "meteo")
        if all(
            may_ask(key, public=public)
            for key in _current.command_sources(command, kind)
        )
    ]
    if len(asked) != 1:
        return command, {}
    return f"{command} kind={asked[0]}", {"kind": asked[0]}


def _states(options: Mapping[str, object]) -> tuple[str, dict[str, object]]:
    main = bool(options.get("main_only", False))
    return (
        f"current hydro-states main_only={'true' if main else 'false'}",
        {"main_only": main},
    )


def _reading_source(options: Mapping[str, object]) -> tuple[str, dict[str, object]]:
    provider, kind = str(options["provider"]), str(options["kind"])
    return f"{_current.COMMAND} {provider} {kind}", {"provider": provider, "kind": kind}


def _stations(options: Mapping[str, object], items: Iterable[Any]) -> tuple[Any, ...]:
    """The records of ``station`` (all without it), as the provider's own address gives."""
    station = options.get("station")
    return tuple(i for i in items if station is None or i.station_code == station)


def _synop(options: Mapping[str, object], items: Iterable[Any]) -> tuple[Any, ...]:
    """``fetch_synop``'s ``station`` and ``station_name`` (a fragment, any case)."""
    name = options.get("station_name")
    wanted = str(name).casefold() if name else None
    return tuple(
        i
        for i in _stations(options, items)
        if wanted is None or wanted in i.station_name.casefold()
    )


def _warnings(options: Mapping[str, object], items: Iterable[Any]) -> tuple[Any, ...]:
    kind = options.get("kind")
    return tuple(i for i in items if kind is None or i.kind == kind)


def _every(options: Mapping[str, object], items: Iterable[Any]) -> tuple[Any, ...]:
    return tuple(items)


def _rows(options: Mapping[str, object], reading: Any) -> object:
    """``read_current``'s ``station`` and ``variables``: the rows of the reading kept."""
    station = options.get("station")
    given = options.get("variables")
    wanted = None
    if given is not None:
        wanted = (
            {given} if isinstance(given, str) else set(cast("Iterable[str]", given))
        )
    return replace(
        reading,
        rows=tuple(
            row
            for row in reading.rows
            if (station is None or row.station == station)
            and (wanted is None or row.variable in wanted)
        ),
    )


_LIVE: Mapping[str, _Live] = {
    "current hydro": _Live(_whole("current hydro"), _stations),
    "current meteo": _Live(_whole("current meteo"), _stations),
    "current synop": _Live(_whole("current synop"), _synop),
    "current warnings": _Live(_warnings_source, _warnings, "kind"),
    "current hydro-states": _Live(_states, _every),
    _current.COMMAND: _Live(_reading_source, _rows),
}
"""The commands of current data answered from a snapshot of their whole answer."""
PMAXTP = "pmaxtp fetch"
"""The command answered from the day's cache of points."""
KEPT_NOTICE = "current_data_kept"
"""The notice of a snapshot served although the last request to its provider failed."""
FIRST_WAIT_S = 5.0
"""How long a request waits for a snapshot nobody has asked for yet [s]."""
FIRST_RETRY_S = 5
"""The ``Retry-After`` of a request that the first reading of a source outlasts."""
KEPT_S: Final[Mapping[str, float]] = {
    "whole": 3600.0,
    "station": CURRENT_TTL_S,
    "stations": 86400.0,
    PMAXTP: PMAXTP_TTL_S,
}
"""How long each form of a provider's answer is kept [s]: the longest an outage is bridged."""
_FORMS = {PMAXTP: PMAXTP, "stations find": "stations"}
"""The form of a command kept by its options; that of the others is ``station``."""
_PAGING = ("limit", "cursor")


def _is_new(envelope: CommandResult[object]) -> bool:
    """Whether an answer is the provider's, not an old one given in its place."""
    result = envelope.result
    return not (isinstance(result, PMaXTPResult) and _pmaxtp_kept.stands_in(result))


class LiveCache:
    """
    The server's own cache of the commands that ask a provider (ADR-044 D2), in memory only.

    Parameters
    ----------
    clock : callable, optional
        Monotonic time in seconds.
    log : ServerLog or None, optional
        Where each request to a provider is logged (`log_upstream`).
    run : callable, optional
        Runs a command (`run_command`'s signature).
    limits : tuple of int, optional
        On a server for the public, the new points of PMAXTP of one client and of all,
        and their window in seconds (``pmaxtp_limit``, ``pmaxtp_total_limit``,
        ``request_window``).
    """

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        log: ServerLog | None = None,
        run: Callable[..., CommandResult[object]] = run_command,
        limits: tuple[int, int, int] = (30, 120, 60),
    ) -> None:
        limit, total, window = limits
        self._cache = ProviderCache[CommandResult[object]](
            KEPT_S, is_ok=_is_new, clock=clock
        )
        self._log = log
        self._run = run
        self._failing: set[str] = set()  # snapshots whose last request failed
        self._clients = RateLimiter(limit, window, clock)
        self._total = RateLimiter(total, window, clock)
        self._waiting = 0
        self._turn = asyncio.Lock()

    @staticmethod
    def serves(command: str, options: Mapping[str, object]) -> bool:
        """Whether a request asks a provider that this cache stands before."""
        if command == "stations find":
            return options.get("source") != "store"
        return command == PMAXTP or command in _LIVE

    def answer(
        self,
        command: str,
        options: Mapping[str, object],
        *,
        client: str = "",
        keep: object = None,
    ) -> Provided[CommandResult[object]]:
        """
        The whole answer a request is narrowed from, from the cache.

        Called in a worker thread of the server's event loop, as every route.

        Parameters
        ----------
        command : str
            A command `serves` names.
        options : Mapping of str to object
            The request's normalized options (`validate_command`).
        client : str, optional
            Who asks (`obserwator.api.front.client_of`), whose new points of PMAXTP are
            counted.
        keep : object, optional
            `run_command`'s: the stations the instance serves.

        Returns
        -------
        tuga.Provided
            The envelope of the whole answer, when its provider was asked and how long
            it is still served.

        Raises
        ------
        ObserwatorError
            The provider's error when it does not answer and nothing is kept;
            ``store_unavailable`` (``details.reason`` ``reading``) while the first reading
            of a whole answer lasts. On a server
            for the public also ``forbidden`` (``public_live``) for ``current read`` of a
            pair read per station only and ``rate_limited`` for a new point of PMAXTP
            past the bounds.
        """
        return from_thread.run(self._answer, command, options, client, keep)

    async def _answer(
        self, command: str, options: Mapping[str, object], client: str, keep: object
    ) -> Provided[CommandResult[object]]:
        public = serves_public()
        by_station = False
        if command == _current.COMMAND:
            provider, kind = str(options.get("provider")), str(options.get("kind"))
            by_station = _current.by_station(provider, kind)
            if by_station and public:
                raise ObserwatorError(
                    message("api.public_by_station", provider=provider, kind=kind),
                    code="forbidden",
                    details={"reason": "public_live", "option": "kind"},
                )
        live = _LIVE.get(command)
        if (
            live is not None
            and not by_station
            and (public or options.get(live.asks) is None)
        ):
            return await self._snapshot(command, options)
        if command == PMAXTP and public:
            return await self._point(options, client)
        given = {name: value for name, value in options.items() if name not in _PAGING}
        return await self._cache.get(
            _FORMS.get(command, "station"),
            command,
            given,
            partial(self._ask, command, given, command, keep),
        )

    async def _ask(
        self,
        command: str,
        options: Mapping[str, object],
        source: str,
        keep: object = None,
    ) -> CommandResult[object]:
        """One request to a provider, in a thread of its own; logged as ``source``."""
        began = time.perf_counter()
        try:
            envelope = await asyncio.to_thread(
                self._run, command, options=options, keep=keep
            )
        except Exception as error:
            log_upstream(self._log, source, time.perf_counter() - began, error=error)
            raise
        seconds = time.perf_counter() - began
        if _is_new(envelope):
            log_upstream(self._log, source, seconds, records=_records(envelope))
        else:
            failure = ObserwatorError(
                message("gui.errors.pmaxtp_stood_in"), code="source_unavailable"
            )
            log_upstream(self._log, source, seconds, error=failure)
        return envelope

    async def _snapshot(
        self, command: str, options: Mapping[str, object]
    ) -> Provided[CommandResult[object]]:
        """
        The whole answer of a source, with `KEPT_NOTICE` while its provider fails.

        A failure is kept for `CURRENT_RETRY_S`, longer than `FIRST_RETRY_S`, so a client
        told to ask again learns of it.
        """
        source, whole = _LIVE[command].source(options)

        async def run() -> CommandResult[object]:
            try:
                envelope = await self._ask(command, whole, source)
            except Exception:
                self._failing.add(source)
                raise
            self._failing.discard(source)
            return envelope

        try:
            async with asyncio.timeout(FIRST_WAIT_S) as limit:
                given = await self._cache.snapshot(
                    "whole",
                    command,
                    whole,
                    run,
                    refresh=CURRENT_TTL_S,
                    retry=CURRENT_RETRY_S,
                )
        except TimeoutError:
            if not limit.expired():
                raise
            raise ObserwatorError(
                message("api.current_reading", seconds=FIRST_RETRY_S),
                code="store_unavailable",
                details={"reason": "reading", "retry_after": FIRST_RETRY_S},
            ) from None
        if source not in self._failing:
            return given
        kept = Notice(
            "warning",
            KEPT_NOTICE,
            message("api.current_data_kept", fetched_at=iso_utc(given.fetched_at)),
        )
        envelope = given.value
        return replace(
            given, value=replace(envelope, notices=(*envelope.notices, kept))
        )

    async def _point(
        self, options: Mapping[str, object], client: str
    ) -> Provided[CommandResult[object]]:
        """
        PMAXTP of the point at the four decimals of IMGW-PIB's address, for the public.

        One live request runs at a time and only a point that needs one is counted. The
        second cache under the first keeps a point that failed from being asked again for
        `PMAXTP_RETRY_S`, while no refusal of a client is kept.
        """
        point = {
            **options,
            "latitude": round(float(cast(float, options["latitude"])), 4),
            "longitude": round(float(cast(float, options["longitude"])), 4),
        }

        async def run() -> CommandResult[object]:
            found = await asyncio.to_thread(_near, point)
            if found is not None:
                return found
            if self._waiting >= PMAXTP_WAITING:
                raise _limited("pmaxtp_busy", PMAXTP_BUSY_S)
            self._waiting += 1
            try:
                async with self._turn:
                    # The request waited for may have brought this answer.
                    found = await asyncio.to_thread(_near, point)
                    if found is not None:
                        return found
                    wait = self._clients.wait(client_key(client))
                    wait = wait or self._total.wait("")
                    if wait:
                        raise _limited("pmaxtp_limit", wait)
                    asked = await self._cache.snapshot(
                        PMAXTP,
                        PMAXTP,
                        point,
                        partial(self._ask, PMAXTP, point, PMAXTP),
                        refresh=PMAXTP_TTL_S,
                        retry=PMAXTP_RETRY_S,
                    )
                    return asked.value
            finally:
                self._waiting -= 1

        return await self._cache.get(PMAXTP, PMAXTP, point, run)

    @staticmethod
    def narrowed(
        whole: CommandResult[object],
        command: str,
        /,
        *,
        options: Mapping[str, object],
        keep: object = None,
    ) -> CommandResult[object]:
        """
        A request's answer from the whole one, as `run_command` would make it.

        The items or rows the request's options keep, a list paged by ``limit`` and
        ``cursor`` with the lines of its page (`obserwator.commands._envelope`). The
        signature is `run_command`'s, so `obserwator.api.instance.Scope.run` takes it.

        Parameters
        ----------
        whole : CommandResult
            The whole answer (`answer`).
        command : str
            The catalog command.
        options : Mapping of str to object
            The request's normalized options.
        keep : object, optional
            Ignored: `answer` was given it.
        """
        live = _LIVE.get(command)
        result: Any = whole.result
        notices = whole.notices
        if live is not None:
            result = live.narrow(options, result)
            station = options.get("station")
            if command == _current.COMMAND and station is not None:
                notices = tuple(of_station(notices, result.provider, str(station)))
                note = no_values(result.provider, str(station))
                # A station asked of its provider by its code has it already, and one
                # whose file failed has its reason.
                known = {note.code, STATIONS_FAILED}
                if not result.rows and all(item.code not in known for item in notices):
                    notices = (*notices, note)
        return _envelope(command, options, result, notices)


def _near(point: Mapping[str, object]) -> CommandResult[object] | None:
    """PMAXTP of a point without a request, from the store or the kept answers."""
    notices: list[Notice] = []
    found = _pmaxtp_kept.near(
        cast(float, point["latitude"]),
        cast(float, point["longitude"]),
        "AMP" if point.get("method") == "AMP" else "POT",
        on_notice=notices.append,
    )
    return None if found is None else _envelope(PMAXTP, point, found, tuple(notices))


def _limited(reason: str, wait: int) -> ObserwatorError:
    return ObserwatorError(
        message("gui.errors.pmaxtp_limit", seconds=wait),
        code="rate_limited",
        details={"reason": reason, "retry_after": wait},
    )
