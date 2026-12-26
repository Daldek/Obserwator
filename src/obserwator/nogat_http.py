"""How a program asks a provider for data: its name, its retries, its second try.

Nogat's reference implementation of DAT-9.3 and DEV-13.2. A project that downloads
from a provider copies this file byte for byte and never edits it (DEV-15.6); a tool
on Szkarpawa may take it through Szkarpawa. It uses the standard library only and
opens no connection: each project keeps its own HTTP client, its timeouts and its
limits of size.

Use, with any client::

    headers = {"User-Agent": user_agent("koga", __version__, ADDRESS)}
    for attempt in itertools.count(1):
        status, retry_after = None, None
        try:
            answer = client.get(url, headers=headers, timeout=30)
        except NetworkError as error:
            failure = error
        else:
            if answer.ok:
                return answer
            status, retry_after = answer.status, answer.headers.get("Retry-After")
            failure = refused(answer)
        pause = pause_before_retry(attempt, status, retry_after)
        if pause is None:
            raise failure
        time.sleep(pause)

Only a request that changes nothing at the provider is repeated so. In a server the
pauses count towards the time the route may take. A paced harvest of many files may
wait longer between its attempts than this module says, never less.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Final

__all__ = [
    "ATTEMPTS",
    "LONGEST_PAUSE_S",
    "SECOND_TRY_AFTER",
    "pause_before_retry",
    "retryable",
    "second_try",
    "user_agent",
]

ATTEMPTS: Final = 3
"""How often a request is sent at most, the first time included."""

LONGEST_PAUSE_S: Final = 60.0
"""The longest pause before a retry [s]; a provider that asks for more gets none."""

SECOND_TRY_AFTER: Final = timedelta(hours=1)
"""How long after its failure a scheduled download is tried once more."""

_TOOL: Final = re.compile(r"[a-z][a-z0-9]*")
_VERSION: Final = re.compile(r"[0-9][0-9A-Za-z.+!-]*")
_ADDRESS: Final = re.compile(r"https://[!-'*-?A-~]+")  # no space, "(", ")" or "@"


def user_agent(tool: str, version: str, address: str) -> str:
    """Return the text a program introduces itself with.

    Parameters
    ----------
    tool : str
        The project's name in lower case (``kartograf``). A project that calls a
        producer's library sends the producer's.
    version : str
        The version of its package.
    address : str
        The https address of the project, where a provider finds whom to write to;
        never a person's name or mail (DAT-9.3).

    Returns
    -------
    str
        ``<tool>/<version> (+<address>)``.

    Raises
    ------
    ValueError
        If a part cannot stand in the header.

    Examples
    --------
    >>> user_agent("kartograf", "0.15.0", "https://github.com/Daldek/Kartograf")
    'kartograf/0.15.0 (+https://github.com/Daldek/Kartograf)'
    """
    for name, value, form in (
        ("tool", tool, _TOOL),
        ("version", version, _VERSION),
        ("address", address, _ADDRESS),
    ):
        if form.fullmatch(value) is None:
            raise ValueError(f"{name} {value!r} cannot stand in a User-Agent")
    return f"{tool}/{version} (+{address})"


def retryable(status: int | None) -> bool:
    """Return whether a failed request may succeed when it is sent again.

    Parameters
    ----------
    status : int or None
        The HTTP status of the answer; ``None`` for no answer at all: a lost
        connection, a timeout, a name that was not found.

    Returns
    -------
    bool
        True without an answer and for 408, 429 and 5xx (DEV-13.2). Any other status
        would come again.
    """
    return status is None or status in (408, 429) or 500 <= status <= 599


def pause_before_retry(
    attempt: int,
    status: int | None,
    retry_after: str | None = None,
    *,
    now: datetime | None = None,
) -> float | None:
    """Return how long to wait before sending a failed request again.

    Parameters
    ----------
    attempt : int
        The number of the attempt that failed, from 1.
    status : int or None
        Its HTTP status; ``None`` for no answer.
    retry_after : str, optional
        The answer's ``Retry-After``: seconds or an HTTP date. A text that is
        neither counts as none.
    now : datetime, optional
        The present moment, with its zone; the clock's by default.

    Returns
    -------
    float or None
        Seconds: 2 after the first attempt, 4 after the second, or what the provider
        asks for where that is longer. ``None``: do not send it again. The attempts
        are used up, the status would come again, or the provider asks for more than
        ``LONGEST_PAUSE_S``, and asking it earlier would not be what it asked for.

    Examples
    --------
    >>> [pause_before_retry(attempt, 503) for attempt in (1, 2, 3)]
    [2.0, 4.0, None]
    >>> pause_before_retry(1, 429, "30"), pause_before_retry(1, 429, "3600")
    (30.0, None)
    """
    if attempt >= ATTEMPTS or not retryable(status):
        return None
    pause = max(2.0**attempt, _asked(retry_after, now))
    return pause if pause <= LONGEST_PAUSE_S else None


def _asked(retry_after: str | None, now: datetime | None) -> float:
    """Return the seconds a ``Retry-After`` asks for, 0 without a readable one."""
    text = (retry_after or "").strip()
    if text.isascii() and text.isdigit():
        return float(text)
    try:
        moment = parsedate_to_datetime(text)
    except ValueError:
        return 0.0
    if moment.tzinfo is None:  # "-0000": UTC without a word about the place
        moment = moment.replace(tzinfo=UTC)
    return (moment - (now or datetime.now(UTC))).total_seconds()


def second_try(failed_at: datetime, next_run: datetime | None) -> datetime | None:
    """Return when a failed scheduled download is tried once more.

    The caller keeps that it was: a second try that fails too is reported and waits
    for the next run (DAT-9.3).

    Parameters
    ----------
    failed_at : datetime
        When the scheduled run failed, its own retries included.
    next_run : datetime or None
        When the schedule starts it next; ``None`` when it does not.

    Returns
    -------
    datetime or None
        ``SECOND_TRY_AFTER`` after the failure; ``None`` when the next run comes no
        later than that.
    """
    moment = failed_at + SECOND_TRY_AFTER
    return None if next_run is not None and next_run <= moment else moment
