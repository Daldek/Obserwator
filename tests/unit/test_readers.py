"""Several files read at a time (`obserwator._readers`)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from obserwator._readers import Readers


def test_the_answers_come_in_the_order_of_the_items():
    assert Readers(4).map(lambda item: item * item, range(100)) == [
        item * item for item in range(100)
    ]
    assert Readers(4).map(str, []) == []


def test_the_first_failure_is_raised_and_nothing_is_begun_after_it():
    begun = []

    def call(item):
        begun.append(item)
        if item >= 3:
            raise ValueError(item)

    with pytest.raises(ValueError, match="3"):
        Readers(2).map(call, range(1000))

    assert len(begun) <= 6


def test_a_process_that_ends_does_not_wait_for_what_is_left_to_read():
    script = (
        "import threading, time\n"
        "from obserwator._readers import Readers\n"
        "begun = threading.Event()\n"
        "def read(item):\n"
        "    begun.set()\n"
        "    time.sleep(3600)\n"
        "job = lambda: Readers(2).map(read, range(100))\n"
        "threading.Thread(target=job, daemon=True).start()\n"
        "begun.wait()\n"
    )

    ended = subprocess.run([sys.executable, "-c", script], timeout=120, check=False)

    assert ended.returncode == 0
