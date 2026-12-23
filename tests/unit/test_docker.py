"""The compose file of the REST server (``docker/docker-compose.yml``)."""

from __future__ import annotations

import re
from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[2] / "docker" / "docker-compose.yml"


def test_the_api_is_published_on_this_computer_only():
    """Clients come through nginx, which limits them; the API's own port is local."""
    text = COMPOSE.read_text(encoding="utf-8")
    ports = re.findall(r'^ {6}- "([\d.:]+:8000)"$', text, flags=re.MULTILINE)

    assert ports == ["127.0.0.1:8000:8000"]
