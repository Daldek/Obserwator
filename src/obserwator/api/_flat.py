"""
The flat fields of a station beside the objects its catalog nests (ADR-044).

A client of the OGC API that draws tables, QGIS first, has one column per property and
writes an object as raw text, into its exports too. So ``stations-*`` gives each fact
such an object holds a property of its own, with its unit in the name (Nogat DEV-8.2),
beside the object, which 4.0.0 leaves out. Two free texts of dates of IMGW-PIB get their
first and last day (`days_of`).

Not flat: an object's keys that only its provider's service uses, the codes of what a
station measures (``datasets`` names its series) and the attributes of CAMELS (``camels``:
hundreds of columns, which `obserwator.store` reads).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import date
from types import MappingProxyType
from typing import Final

from obserwator._field_names import gauge_zero_vertical_crs

__all__ = ["days_of", "flat_fields"]

_Object = Mapping[str, object]

_THRESHOLDS: Final = ("spa1", "spa2", "spa3", "drought", "q50")
_HYDROGEOLOGY: Final = (
    *("automatic", "point_type", "confinement", "stratigraphy", "lithology", "medium"),
    *("bore_depth_m", "final_depth_m", "water_struck_m", "water_rest_m"),
    *("screen_top_m", "screen_bottom_m", "observed_from", "observed_to"),
    *("voivodeship", "county", "commune", "jcwpd"),
    *("psh_number", "cbdh_number", "eu_code", "border_number", "pressure_number"),
    *("chemical_number", "chemical_analyses"),
    *("research_number", "research_monitoring"),
)
_SYKE_LEVELS: Final = ("N2000", "N60", "N43", "NN", "LN")
_DATES: Final = ("absolute_max_level", "absolute_min_level")
"""The catalog's properties whose ``<name>_dates`` are a free text of dates."""

_DAY: Final = r"\d{4}-\d{2}-\d{2}|\d{1,2}[.-]\d{1,2}[.-]\d{4}"
_CLOCK: Final = r"(?:\d{1,2}(?::\d{2}){0,2})"
_MOMENT: Final = rf"(?:{_DAY})(?: +{_CLOCK})?"
_SPAN: Final = rf"{_MOMENT}(?: *- *(?:{_MOMENT}|{_CLOCK}))?"
_WHOLE: Final = re.compile(rf" *{_SPAN}(?: *, *{_SPAN})* *,? *")
_ANY_DAY: Final = re.compile(_DAY)


def _object(value: object) -> _Object:
    return value if isinstance(value, Mapping) else {}


def _measure(value: object) -> object:
    """
    A measured number as a decimal: 0 is a value there, and none is null.

    QGIS types a column of whole numbers as such and shows an empty one as 0.
    """
    return float(value) if isinstance(value, int) else value


def _span(found: _Object) -> dict[str, object]:
    """The provider's own span of a station: not the years this server holds."""
    return {
        "provider_first_day": found.get("first"),
        "provider_last_day": found.get("last"),
    }


def _thresholds(found: _Object) -> dict[str, object]:
    # The catalog refuses another unit than these (`obserwator.providers.cz.chmu`).
    fields = {
        f"threshold_{variable.lower()}_{name}_{unit}": _measure(
            _object(found.get(variable)).get(name)
        )
        for variable, unit in (("H", "cm"), ("Q", "m3_per_s"))
        for name in _THRESHOLDS
    }
    return {**fields, "threshold_quantity": found.get("type")}


def _hydrogeology(found: _Object) -> dict[str, object]:
    return {name: found.get(name) for name in _HYDROGEOLOGY}


def _platform(found: _Object) -> dict[str, object]:
    datum = found.get("sea_level_datum")
    key = None
    if isinstance(datum, str):
        # A chart datum by its national realisation is one key (Nogat DAT-5.2)
        chart = datum.startswith("BSCD2000(")
        key = "BSCD2000" if chart else gauge_zero_vertical_crs(datum)
    levels = _object(found.get("levels"))
    return {
        "platform_types": found.get("types"),
        "institution": found.get("institution"),
        "institution_edmo_code": found.get("institution_edmo_code"),
        "wmo_code": found.get("wmo_platform_code"),
        "last_observation": found.get("last_observation"),
        "data_mode": found.get("data_mode"),
        "sea_level_datum": datum,
        "sea_level_vertical_crs": key,
        "depths_m": "; ".join(f"{name}: {text}" for name, text in levels.items())
        or None,
    }


def _fmi(found: _Object) -> dict[str, object]:
    networks = _object(found.get("networks"))
    return {
        "networks": "; ".join(str(name) for name in networks.values()) or None,
        "region": found.get("region"),
        "wmo_code": found.get("wmo"),
        "icao_code": found.get("icao"),
        **_span(found),
    }


def _smhi(found: _Object) -> dict[str, object]:
    return {
        "catchment_name": found.get("catchment_name"),
        "catchment_number": found.get("catchment_number"),
        **_span(found),
    }


def _syke(found: _Object) -> dict[str, object]:
    names = ("basin", "sub_basin", "lake", "municipality")
    levels = _object(found.get("height_systems"))
    return {
        **{name: found.get(name) for name in names},
        # A station without one has an empty text there
        "quantities": found.get("quantities") or None,
        "running_quantities": found.get("running_quantities") or None,
        **{
            f"gauge_zero_{name.lower()}_cm": _measure(levels.get(name))
            for name in _SYKE_LEVELS
        },
        **_span(found),
    }


_OBJECTS: Final[Mapping[str, Callable[[_Object], dict[str, object]]]] = (
    MappingProxyType(
        {
            "thresholds": _thresholds,
            "hydrogeology": _hydrogeology,
            "platform": _platform,
            "fmi": _fmi,
            "smhi": _smhi,
            "syke": _syke,
        }
    )
)
"""The nested property of a catalog and what its facts are called flat."""


def _date(text: str) -> date:
    first, second, third = (int(part) for part in re.split(r"[.-]", text))
    return (
        date(first, second, third) if first > 31 else date(third, second, first)
    )  # the year stands first or last


def days_of(text: object) -> tuple[str | None, str | None]:
    """
    The first and the last day a free text of dates names, ISO 8601; else two None.

    IMGW-PIB writes the days of a gauge's extreme level by hand: days and spans, by
    commas, with or without a time, the year first or last. Every part must be read as
    a day: of ``2007-07, 2007-08`` or ``1983-09-11,w`` no day is known to be the last.

    Examples
    --------
    >>> days_of("2006-06-04, 2010-06-03 - 2010-06-04")
    ('2006-06-04', '2010-06-04')
    >>> days_of("1.11.2017"), days_of("2007-07, 2007-08")
    (('2017-11-01', '2017-11-01'), (None, None))
    """
    if not isinstance(text, str) or _WHOLE.fullmatch(text) is None:
        return None, None
    try:
        days = [_date(found) for found in _ANY_DAY.findall(text)]
    except ValueError:  # no day of the calendar
        return None, None
    return min(days).isoformat(), max(days).isoformat()


def flat_fields(names: Mapping[str, object], properties: _Object) -> dict[str, object]:
    """
    The flat fields of a station, every one of its collection, null without a value.

    Parameters
    ----------
    names : Mapping
        The properties of the collection's catalog, by name.
    properties : Mapping of str to object
        The station's own.

    Returns
    -------
    dict of str to object
        The fields of the nested objects and texts the catalog has; none that the
        catalog itself names.
    """
    fields: dict[str, object] = {}
    for name, taken_apart in _OBJECTS.items():
        if name in names:
            fields |= taken_apart(_object(properties.get(name)))
    for name in _DATES:
        if f"{name}_dates" in names:
            first, last = days_of(properties.get(f"{name}_dates"))
            fields |= {f"{name}_first_day": first, f"{name}_last_day": last}
    return {name: value for name, value in fields.items() if name not in names}
