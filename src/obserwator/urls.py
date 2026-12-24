"""
URL builders for IMGW live services.

Archive file URLs come from the dataset registry
(``obserwator.archive_files(dataset, years=...)[i].url``).

Examples
--------
>>> from obserwator.urls import build_pmaxtp_url
>>> build_pmaxtp_url(52.23, 21.01, method="AMP")
'https://powietrze.imgw.pl/tpmax-api-2026/point/A/KS/52.2300/21.0100'
"""

from typing import Literal

from obserwator.exceptions import ObserwatorValidationError
from obserwator.messages import message

IMGW_PUBLIC_DATA_URL = "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne"
IMGW_API_URL = "https://danepubliczne.imgw.pl/api/data"
# The address and the edition of the atlas change together: the years of the series
# behind the values are in no answer. The live test compares the address with the one
# IMGW-PIB's own page asks.
IMGW_PMAXTP_URL = "https://powietrze.imgw.pl/tpmax-api-2026/point"
IMGW_PMAXTP_EDITION = "1996-2025"
"""The edition of the PMAXTP atlas at `IMGW_PMAXTP_URL`: the years of its series."""
IMGW_PMAXTP_FIRST_EDITION = "1986-2015"
"""The edition of the values stored before a cell named its own."""
_PMAXTP_METHODS = ("POT", "AMP")


def build_pmaxtp_url(
    latitude: float,
    longitude: float,
    *,
    method: Literal["POT", "AMP"] = "POT",
) -> str:
    """
    Build the URL of a point in IMGW-PIB's PMAXTP API (grid cells).

    Parameters
    ----------
    latitude : float
        Latitude in decimal degrees.
    longitude : float
        Longitude in decimal degrees.
    method : {"POT", "AMP"}, optional
        Calculation method: peaks over threshold (default) or annual maxima.

    Returns
    -------
    str
        URL for the PMAXTP API endpoint.

    Raises
    ------
    ObserwatorValidationError
        If ``method`` is not ``"POT"`` or ``"AMP"`` (``details`` ``option`` and
        ``allowed``).
    """
    if method not in _PMAXTP_METHODS:
        raise ObserwatorValidationError(
            message("urls.unknown_pmaxtp_method_allowed_pot", method=method),
            details={"option": "method", "allowed": list(_PMAXTP_METHODS)},
        )
    return f"{IMGW_PMAXTP_URL}/{method[0]}/KS/{latitude:.4f}/{longitude:.4f}"


def build_api_url(
    endpoint: str,
    /,
    *,
    station: str | None = None,
    station_name: str | None = None,
) -> str:
    """
    Build URL for IMGW real-time API.

    Parameters
    ----------
    endpoint : str
        API endpoint (``hydro``, ``meteo``, ``synop``, ``warningshydro``,
        ``warningsmeteo``).
    station : str or None, optional
        Station code; takes precedence over ``station_name``.
    station_name : str or None, optional
        Station name (for synop).

    Returns
    -------
    str
        URL for the IMGW API endpoint.
    """
    url = f"{IMGW_API_URL}/{endpoint}"

    if station:
        url += f"/id/{station}"
    elif station_name:
        url += f"/station/{station_name}"

    return url


__all__ = [
    "IMGW_PUBLIC_DATA_URL",
    "IMGW_API_URL",
    "IMGW_PMAXTP_URL",
    "IMGW_PMAXTP_EDITION",
    "IMGW_PMAXTP_FIRST_EDITION",
    "build_pmaxtp_url",
    "build_api_url",
]
