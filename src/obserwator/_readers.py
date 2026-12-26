"""
Several files read at a time, by threads that end with the process.

A disk serves several requests sooner together than one after the other, most of all when
other programs keep it busy. ``concurrent.futures`` is not used for it: at the end of the
process it first does all that was asked of it, so a server stopped during a reading of
minutes would go on reading.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from typing import Any


class Readers:
    """
    A ``map`` whose calls run in several daemon threads.

    Parameters
    ----------
    count : int
        How many calls run at a time.
    """

    def __init__(self, count: int) -> None:
        self._count = count

    def map[T, R](self, call: Callable[[T], R], items: Iterable[T]) -> list[R]:
        """
        What ``call`` returns for each item, in their order.

        Raises
        ------
        BaseException
            What ``call`` raised for the first of the items it failed for; no item is
            begun after a failure, or after the waiting thread is interrupted.
        """
        given = list(items)
        found: list[Any] = [None] * len(given)
        failed: dict[int, BaseException] = {}
        left = iter(range(len(given)))
        lock = threading.Lock()
        stopped = threading.Event()

        def work() -> None:
            while not stopped.is_set():
                with lock:
                    index = next(left, None)
                if index is None:
                    return
                try:
                    found[index] = call(given[index])
                except BaseException as exc:
                    failed[index] = exc
                    stopped.set()

        threads = [
            threading.Thread(target=work, name="obserwator-reader", daemon=True)
            for _ in range(min(self._count, len(given)))
        ]
        try:
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            stopped.set()
        if failed:
            raise failed[min(failed)]
        return found
