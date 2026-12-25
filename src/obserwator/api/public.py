"""
What a server whose answers go out to anybody asks its providers: only its own cache.

Such a server serves a front (`obserwator.api.front`, ADR-062), or has the deprecated
public mode ``OBSERWATOR_API_PUBLIC=true`` (``[obserwator] api_public``, read on every
request; ADR-044), which 4.0.0 removes:

- `PublicMode`, an ASGI middleware, the public mode's alone, since the front's layer has
  its own limit and refusals: each client address is limited as the GUI's
  (`obserwator.gui._traffic.RateLimit`; ``request_limit`` requests in
  ``request_window`` seconds, Nogat DEV-15.9), over the limit ``429`` ``rate_limited``
  with ``Retry-After``; uvicorn takes the address from ``X-Forwarded-For`` only from the
  local proxy, and it stays in memory for the window only, in no log (DEV-15.10).
  ``/health`` and the three static files of the API page (`obserwator.api.api_docs`)
  are not counted. Every ``POST``, ``?check=true`` included, and ``/mcp`` are ``403``
  ``forbidden`` (``details.reason`` ``public_read_only``) before their body is read.
- `refuse`: ``stations find`` with ``source=live`` (its default) and ``store sync --check``,
  which ask a provider on every request, are ``403`` ``forbidden`` (``public_live``);
  so is ``current read`` of a pair read per station only (`LiveCache.answer`).
- `LiveCache`: every other command that asks a provider (``network``) answers only from
  the server's own cache, the GUI's code (`obserwator.gui._live`), never by one request
  to a provider per request of a client: ``current *`` and ``current read`` from a
  snapshot of the whole answer of their source (`Snapshots`, asked again after
  `CURRENT_TTL_S`, an expired one served while its refresh runs and, with the notice
  `KEPT_NOTICE`, while the provider fails, at most `CURRENT_KEPT_S` after it was asked
  for), narrowed to the request's options as the provider would narrow it;
  ``pmaxtp fetch`` from a day's cache per method and
  point at the four decimals of IMGW-PIB's address (`PointCache`), whose answer names
  that point, then from the raw root and the answers kept on disk
  (`obserwator._pmaxtp_kept`, ADR-058). The OGC API's ``latest-*`` collections read the same snapshots in either
  mode (`obserwator.api.ogcapi`).

On any other server nothing of this applies: a network command asks its provider per
request, as before.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING, Any, cast

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from obserwator import _pmaxtp_kept
from obserwator.api import _current
from obserwator.api.api_docs import PAGE_FILES
from obserwator.api.errors import problem_response
from obserwator.api.front import front_keys, serves_public
from obserwator.commands import _envelope, run_command
from obserwator.config import settings
from obserwator.current import no_values
from obserwator.exceptions import ObserwatorError
from obserwator.gui._live import (
    PmaxtpMethod,
    PointCache,
    Snapshots,
    _in_thread,
)
from obserwator.gui._traffic import RateLimit
from obserwator.messages import message
from obserwator.store.live_tail import upstream_record
from obserwator.store.types import CommandResult, Notice

if TYPE_CHECKING:
    from obserwator.models import PMaXTPResult
    from obserwator.nogat_logging import ServerLog

__all__ = ["Fresh", "LiveCache", "PublicMode", "log_upstream", "refuse"]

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
    seconds (`RateLimit`, the GUI's), every request counted.

    Parameters
    ----------
    app : ASGIApp
        The wrapped app.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._lock = threading.Lock()
        self._rate: RateLimit | None = None

    def _limit(self) -> RateLimit:
        """The limit of the settings in force: a new window when they change."""
        wanted = (settings.request_limit, settings.request_window)
        with self._lock:
            rate = self._rate
            if rate is None or (rate.limit, rate.window) != wanted:
                rate = self._rate = RateLimit(limit=wanted[0], window=wanted[1])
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
        wait = self._limit().admit(str(client[0]) if client else "")
        request = Request(scope)
        if wait is not None:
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


@dataclass(frozen=True)
class Fresh:
    """
    What a cached answer was made from (its ETag) and how long it is still served.

    Attributes
    ----------
    serials : tuple of int
        The serials of the snapshots or kept answers it was made from.
    max_age : int
        Their remaining life [s]: 0 for an expired snapshot served while it refreshes.
    fetched_at : str or None
        When the answer was fetched (UTC, ISO 8601 with ``Z``).
    """

    serials: tuple[int, ...]
    max_age: int
    fetched_at: str | None = None


Narrow = Callable[[Mapping[str, object], Any], object]


@dataclass(frozen=True)
class _Live:
    """How a command is answered from a snapshot: its source and the narrowing."""

    source: Callable[[Mapping[str, object]], tuple[str, dict[str, object]]]
    narrow: Narrow


def _whole(
    command: str,
) -> Callable[[Mapping[str, object]], tuple[str, dict[str, object]]]:
    """The source of a command whose whole answer takes no option."""
    return lambda options: (command, {})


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
    "current warnings": _Live(_whole("current warnings"), _warnings),
    "current hydro-states": _Live(_states, _every),
    _current.COMMAND: _Live(_reading_source, _rows),
}
"""The commands of current data answered from a snapshot of their whole answer."""
PMAXTP = "pmaxtp fetch"
"""The command answered from the day's cache of points."""
KEPT_NOTICE = "current_data_kept"
"""The notice of a snapshot served although the last request to its provider failed."""


class LiveCache:
    """
    The server's own cache of the commands that ask a provider (ADR-044 D2), in memory only.

    Parameters
    ----------
    clock : callable, optional
        Monotonic time in seconds.
    log : ServerLog or None, optional
        Where each request to a provider is logged (`log_upstream`).
    start : callable, optional
        Runs a snapshot's refresh in the background: a daemon thread by default.
    run : callable, optional
        Runs a command for its whole answer (`run_command`'s signature).
    limits : tuple of int, optional
        The new points of PMAXTP of one client and of all, and their window in seconds
        (``pmaxtp_limit``, ``pmaxtp_total_limit``, ``request_window``; `PointCache`).
    """

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        log: ServerLog | None = None,
        start: Callable[[Callable[[], None]], None] = _in_thread,
        run: Callable[..., CommandResult[object]] = run_command,
        limits: tuple[int, int, int] = (30, 120, 60),
    ) -> None:
        self.snapshots: Snapshots[CommandResult[object]] = Snapshots(
            clock=clock,
            log=log,
            start=start,
            record=log_upstream,
            count=_records,
            public=serves_public,
        )
        limit, total, window = limits
        self.points: PointCache[CommandResult[object]] = PointCache(
            limit=limit,
            total=total,
            window=window,
            clock=clock,
            log=log,
            record=log_upstream,
            source=PMAXTP,
            stands_in=lambda envelope: _pmaxtp_kept.stands_in(
                cast("PMaXTPResult", envelope.result)
            ),
        )
        self._run = run

    @staticmethod
    def serves(command: str) -> bool:
        """Whether a command is answered from this cache on a server for the public."""
        return command == PMAXTP or command in _LIVE

    def answer(
        self, command: str, options: Mapping[str, object], *, client: str = ""
    ) -> tuple[CommandResult[object], Fresh]:
        """
        The whole answer a request is narrowed from, from the cache.

        Parameters
        ----------
        command : str
            ``current *``, ``current read`` or ``pmaxtp fetch``.
        options : Mapping of str to object
            The request's normalized options (`validate_command`).
        client : str, optional
            Who asks (`obserwator.api.front.client_of`), whose new points of PMAXTP are
            counted.

        Returns
        -------
        tuple of (CommandResult, Fresh)
            The envelope of the whole answer (of ``pmaxtp fetch``: of the point at four
            decimals) and what it was made from.

        Raises
        ------
        ObserwatorError
            ``forbidden`` (``public_live``) for ``current read`` of a pair read per
            station only; ``rate_limited`` for a new point of PMAXTP past the bounds;
            the provider's error when its source never answered or, for the public, not
            for `CURRENT_KEPT_S`.
        """
        if command == PMAXTP:
            return self._point(options, client)
        if command == _current.COMMAND:
            provider, kind = str(options.get("provider")), str(options.get("kind"))
            if _current.by_station(provider, kind):
                raise ObserwatorError(
                    message("api.public_by_station", provider=provider, kind=kind),
                    code="forbidden",
                    details={"reason": "public_live", "option": "kind"},
                )
        source, whole = _LIVE[command].source(options)
        self.snapshots.add(source, partial(self._run, command, options=whole))
        snapshot = self.snapshots.get(source)
        if snapshot.items is None:
            raise snapshot.error or ObserwatorError(
                message("api.no_snapshot", source=source), code="source_unavailable"
            )
        fresh = Fresh(
            (snapshot.serial,),
            int(self.snapshots.remaining(snapshot)),
            snapshot.fetched_at,
        )
        if snapshot.error is None:
            return snapshot.items, fresh
        kept = Notice(
            "warning",
            KEPT_NOTICE,
            message("api.current_data_kept", fetched_at=snapshot.fetched_at),
        )
        return replace(snapshot.items, notices=(*snapshot.items.notices, kept)), fresh

    def _point(
        self, options: Mapping[str, object], client: str
    ) -> tuple[CommandResult[object], Fresh]:
        """PMAXTP of the point at the four decimals of IMGW-PIB's address, a day."""
        latitude = float(cast(float, options["latitude"]))
        longitude = float(cast(float, options["longitude"]))
        point: dict[str, object] = {
            "latitude": round(latitude, 4),
            "longitude": round(longitude, 4),
        }
        if "method" in options:
            point["method"] = options["method"]
        method: PmaxtpMethod = "AMP" if options.get("method") == "AMP" else "POT"

        def near() -> CommandResult[object] | None:
            notices: list[Notice] = []
            found = _pmaxtp_kept.near(
                round(latitude, 4),
                round(longitude, 4),
                method,
                on_notice=notices.append,
            )
            if found is None:
                return None
            return _envelope(PMAXTP, point, found, tuple(notices))

        key = (method, f"{latitude:.4f}", f"{longitude:.4f}")
        kept = self.points.get(
            key,
            partial(self._run, PMAXTP, options=point),
            client=client,
            near=near,
        )
        fresh = Fresh((kept.serial,), int(self.points.remaining(kept)), kept.fetched_at)
        return kept.value, fresh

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
            Ignored: no cached command filters stations by a ``keep``.
        """
        if command == PMAXTP:
            return whole
        result: Any = _LIVE[command].narrow(options, whole.result)
        notices = whole.notices
        station = options.get("station")
        if command == _current.COMMAND and station is not None and not result.rows:
            notices = (*notices, no_values(result.provider, str(station)))
        return _envelope(command, options, result, notices)
