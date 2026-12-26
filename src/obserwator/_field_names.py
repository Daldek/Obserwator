"""
The new field names of Nogat's data model, read beside the old ones (DAT-1.1).

A document may hold either name of a field, or both: the new one counts. It is found by
its presence, never by a version, and what is read goes on under the name Obserwator
still writes, so nothing past the readers of files and programs sees two names. The
files themselves stay as they were written (DAT-1.2).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = [
    "both_names",
    "computed_as",
    "gauge_zero_datum",
    "own_names",
    "program_names",
]

_NEW_NAMES: Mapping[str, str] = {
    "station": "station_code",
    "gauge_zero_datum": "gauge_zero_vertical_crs",
    "hydrolog_version": "computed_with",
    "flow_m3s": "flow_m3_per_s",
    "wind_speed_ms": "wind_speed_m_per_s",
    "air_temp_c": "air_temp_degc",
    "water_temp_c": "water_temp_degc",
    "temperature_c": "temperature_degc",
}
_GAUGE_ZERO = _NEW_NAMES["gauge_zero_datum"]
# The keys of the height systems (DAT-5.2) and the names the catalogs hold for them:
# those of IMGW-PIB's station pages and of Syke's tables, as published.
_HEIGHT_SYSTEMS: Mapping[str, str] = {
    "EPSG:9651": "EVRF2007",
    "EPSG:9650": "Kronsztad86",
    "EPSG:8357": "Bpv",
    "EPSG:7837": "DHHN2016",
    "EPSG:5613": "RH2000",
    "EPSG:3900": "N2000",
    "EPSG:5717": "N60",
    "EPSG:9663": "EH2000",
    "EPSG:9666": "LAS07",
    "EPSG:5799": "DVR90",
}

_DEGREES = (
    *("tmax", "tmin", "tmean", "max", "min", "normal", "anomaly", "dtr"),
    *("frost_tmin", "tropical_tmin", "hot_tmax", "ice_tmax", "summer_tmax"),
    *("growing_base", "heating_base", "heating_limit"),
)
_PROGRAMS: Mapping[str, tuple[int, Mapping[str, str]]] = {
    "hydrometrics rating-curve": (
        7,  # 4 to 6 are releases that changed more than names
        {
            "reference_discharge_m3_per_s": "reference_discharge_m3s",
            "discharge_at_reference_m3_per_s": "discharge_at_reference_m3s",
        },
    ),
    "hydrometrics water-level-zones": (
        7,
        {
            "frequency_percent": "frequency_pct",
            "duration_percent": "duration_pct",
            "cumulative_frequency_percent": "cumulative_frequency_pct",
        },
    ),
    "series duration-curve": (
        4,
        {
            "exceedances_percent": "exceedance_percents",
            "curve_exceedances_percent": "curve_exceedance_percents",
        },
    ),
    "climate temperature": (
        5,  # 4 is Meteorolog 0.4.1, which changed numbers
        {f"{name}_degc": f"{name}_c" for name in _DEGREES},
    ),
}
"""
The commands of the programs whose results changed the names of fields alone: the
``computation_version`` that did it, and the old name of each new one.
"""


def both_names(schema: Mapping[str, Any]) -> dict[str, Any]:
    """
    The JSON Schema of an object of Obserwator with both names of its renamed fields.

    The old one is ``deprecated``; where it was required, one of the two is.
    """
    fields: dict[str, Any] = {}
    for name, form in schema["properties"].items():
        new = _NEW_NAMES.get(name)
        if new is None:
            fields[name] = form
            continue
        # The new field names the tool, its version and the command's, not a version.
        fields[new] = (
            {"description": "The tool that computed, its version and its command's"}
            if name == "hydrolog_version"
            else form
        )
        fields[name] = {
            **form,
            "deprecated": True,
            "description": f"The old name of `{new}`",
        }
    required = schema.get("required", [])
    either = [
        {"anyOf": [{"required": [_NEW_NAMES[name]]}, {"required": [name]}]}
        for name in required
        if name in _NEW_NAMES
    ]
    return {
        **schema,
        "properties": fields,
        **(
            {"required": [n for n in required if n not in _NEW_NAMES]} if either else {}
        ),
        **({"allOf": either} if either else {}),
    }


def _renamed(value: Any, old_names: Mapping[str, str]) -> Any:
    """A JSON value with the old name of each field, the value of the new one."""
    if isinstance(value, list):
        return [_renamed(item, old_names) for item in value]
    if not isinstance(value, dict):
        return value
    present = {old_names[name] for name in value if name in old_names}
    return {
        old_names.get(name, name): _renamed(item, old_names)
        for name, item in value.items()
        if name not in present
    }


def program_names(command: str, document: Mapping[str, Any]) -> Mapping[str, Any]:
    """A program's answer to ``command`` with the old names of its fields."""
    if command not in _PROGRAMS:
        return document
    found: Mapping[str, Any] = _renamed(document, _PROGRAMS[command][1])
    return found


def computed_as(command: str, version: int) -> int:
    """
    The ``computation_version`` of ``command`` whose numbers ``version`` gives.

    A version that only renamed fields computes what the one before it did, so a result
    stored under that one is taken over, not computed again (DAT-7.3).
    """
    renaming = _PROGRAMS.get(command)
    return version - 1 if renaming is not None and version == renaming[0] else version


def gauge_zero_datum(properties: dict[str, Any]) -> dict[str, Any]:
    """
    A station's properties with ``gauge_zero_datum``, also from its new name.

    The key of a height system becomes the name the catalogs hold; one without such a
    name stays as it is.
    """
    if _GAUGE_ZERO not in properties:
        return properties
    found = dict(properties)
    system = found.pop(_GAUGE_ZERO)
    found["gauge_zero_datum"] = (
        _HEIGHT_SYSTEMS.get(system, system) if isinstance(system, str) else system
    )
    return found


def own_names(record: Mapping[str, Any]) -> dict[str, Any]:
    """
    A station's record of analyses with ``station`` and each result's ``program``.

    Their new names are ``station_code`` and ``computed_with``, whose ``tool`` is the
    program's ``name``.
    """
    found = dict(record)
    if "station_code" in found:
        found["station"] = found.pop("station_code")
    results = found.get("results")
    if isinstance(results, list):
        found["results"] = [
            _with_program(entry) if isinstance(entry, dict) else entry
            for entry in results
        ]
    return found


def _with_program(entry: dict[str, Any]) -> dict[str, Any]:
    """A result's entry with ``program`` from ``computed_with``, where it has one."""
    made = entry.get("computed_with")
    if not isinstance(made, Mapping):
        return entry
    program = {
        "name": made["tool"],
        "version": made["version"],
        "computation_version": made.get("computation_version"),
    }
    rest = {name: value for name, value in entry.items() if name != "computed_with"}
    return {**rest, "program": program}
