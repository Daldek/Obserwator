"""
Live check that PMAXTP is asked where IMGW-PIB's own page asks it.

Marked ``live``; the gate leaves it out and ``-m live`` runs it::

    uv run pytest tests/live/test_pmaxtp_live.py -m live

One GET of the page's configuration. A new edition of the atlas gets an address of
its own while the former one goes on answering with the former values, so nothing
else would show the change. A failure means: compare the answers of both addresses,
then change `IMGW_PMAXTP_URL` and `IMGW_PMAXTP_EDITION` together. Skipped when the
page cannot be reached.
"""

import re

import httpx
import pytest

from obserwator._client import USER_AGENT
from obserwator.urls import IMGW_PMAXTP_URL

pytestmark = pytest.mark.live

PAGE_CONFIG = "https://klimat.imgw.pl/opady-maksymalne/js/pmaxtp-config.js"


def test_the_page_asks_the_address_obserwator_asks():
    try:
        answer = httpx.get(
            PAGE_CONFIG, timeout=60.0, headers={"User-Agent": USER_AGENT}
        )
    except httpx.TransportError as exc:
        pytest.skip(f"IMGW-PIB's page cannot be reached: {exc}")

    assert answer.status_code == 200, "the page's configuration has moved"
    addresses = re.findall(r"""\bapiUrl\s*=\s*["']([^"']+)["']""", answer.text)
    assert addresses == [IMGW_PMAXTP_URL.removesuffix("point")]
