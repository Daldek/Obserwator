"""Pydantic models of the system routes outside the command catalog."""

from pydantic import BaseModel


class HealthCheck(BaseModel):
    """Answer of GET /health (Nogat AGI-6.11): the state, the tool and its version."""

    status: str = "ok"
    app: str = "obserwator"
    version: str = "1.0.0"
