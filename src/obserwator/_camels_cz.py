"""
The release of ČHMÚ's CAMELS-CZ that Obserwator knows and the layout it reads (ADR-073).

CAMELS-CZ (Czech Hydrometeorological Institute, Krejčí, Nearing; Nogat ECO-086) publishes
on Zenodo, for the catchments of 249 ČHMÚ gauges, daily catchment means of ERA5-Land and
of ČHMÚ's own precipitation and temperature, and three files of attributes. The record's
metadata name CC BY 4.0, the licence file inside the ZIP CC BY-NC 4.0: the stricter one
governs until the authors say otherwise.

The publisher labels no version, so a release is named by its record. `RELEASES` pins the
one supported (its record also holds a ZIP without ČHMÚ's forcing and a ZIP of hours,
neither read); `REFUSED` are the older records: 17338511 holds no files, 17593968 a
``.tgz``, which nothing reads in place.

A gauge has the name of ČHMÚ's forecasting system (``U4326000``). Its station number is
no rule of that name (nine gauges differ), so it is read from the attribute table of the
catchments' shapefile (`CamelsData.code_table`). The facts were read on 2026-12-25 from the record,
the ZIP's central directory and members read by HTTP range requests, the header of every
series file among them.
"""

from __future__ import annotations

import re

from obserwator._camels import CamelsData, Release
from obserwator.messages.legal import (
    CAMELS_CZ_AUTHORS,
    CAMELS_CZ_DOI,
    CAMELS_CZ_TITLE,
    CAMELS_CZ_YEAR,
)

__all__ = [
    "CAMELS_CZ",
    "CHMU_COLUMNS",
    "ERA5_LAND_COLUMNS",
    "REFUSED",
    "RELEASES",
    "SERIES_HEADER",
]

_FOLDER = "camelscz"
_ATTRIBUTES = tuple(
    (
        group,
        re.compile(rf"(?:^|/)attributes/{_FOLDER}/attributes_{group}_camelscz\.csv"),
    )
    for group in ("other", "caravan", "hydroatlas")
)
"""The attribute files, each with its group in the catalog's ``camels`` object."""
RELEASES: tuple[Release, ...] = (
    Release(
        version="17769325",
        record="17769325",
        doi=CAMELS_CZ_DOI,
        published="2025-11-30",
        file="CAMELS-CZ.zip",
        size=706_970_757,
        md5="f614413ba5c58630ce5cae4ed1fc7e3c",
        authors=CAMELS_CZ_AUTHORS,
        year=CAMELS_CZ_YEAR,
        title=CAMELS_CZ_TITLE,
        attribute_files=_ATTRIBUTES,
    ),
)
"""The supported releases, oldest first; the last is the default."""

REFUSED: dict[str, str] = {"17338511": "17338511", "17593968": "17593968"}
"""Known releases Obserwator refuses, by version (their record), with their record."""

_HOURLY_MEANS = (
    ("SWE", "mm", "snow_depth_water_equivalent"),
    ("net_shortwave", "W/m2", "surface_net_solar_radiation"),
    ("net_longwave", "W/m2", "surface_net_thermal_radiation"),
    ("surface_pressure", "kPa", "surface_pressure"),
    ("Tmean", "degC", "temperature_2m"),
    ("dew_point", "degC", "dewpoint_temperature_2m"),
    ("wind_east", "m/s", "u_component_of_wind_10m"),
    ("wind_north", "m/s", "v_component_of_wind_10m"),
    ("soil_water_1", "m3/m3", "volumetric_soil_water_layer_1"),
    ("soil_water_2", "m3/m3", "volumetric_soil_water_layer_2"),
    ("soil_water_3", "m3/m3", "volumetric_soil_water_layer_3"),
    ("soil_water_4", "m3/m3", "volumetric_soil_water_layer_4"),
)
"""The quantities given as the mean, least and greatest hour of a day: variable, unit, column."""


def _statistic(variable: str, statistic: str) -> str:
    """The variable of a quantity's daily statistic: ``Tmax``, ``SWE_max``, ``SWE``."""
    if variable == "Tmean":
        return f"T{statistic}"
    return variable if statistic == "mean" else f"{variable}_{statistic}"


ERA5_LAND_COLUMNS: tuple[tuple[str, str, str], ...] = (
    *(
        (_statistic(variable, statistic), unit, f"{column}_{statistic}_ERA5_LAND")
        for statistic in ("mean", "min", "max")
        for variable, unit, column in _HOURLY_MEANS
    ),
    ("P", "mm", "total_precipitation_sum_ERA5_LAND"),
    ("PET_era5_land", "mm", "potential_evaporation_sum_ERA5_LAND"),
    ("PET_penman", "mm", "potential_evaporation_sum_FAO_PENMAN_MONTEITH_ERA5_LAND"),
)
"""The 39 columns of ERA5-Land in the order of the files: variable, unit, column."""
CHMU_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("Tmax", "degC", "temperature_2m_max_CHMI"),
    ("Tmin", "degC", "temperature_2m_min_CHMI"),
    ("Tmean", "degC", "temperature_2m_mean_CHMI"),
    ("P", "mm", "total_precipitation_sum_CHMI"),
    ("PET_penman", "mm", "potential_evaporation_sum_FAO_PENMAN_MONTEITH_CHMI"),
)
"""The five columns of ČHMÚ's forcing in the order of the files: variable, unit, column."""
SERIES_HEADER: tuple[str, ...] = (
    "date",
    *(column for _, _, column in ERA5_LAND_COLUMNS),
    # ČHMÚ's daily discharge over the catchment's area, which Obserwator holds straight
    # from ČHMÚ: no series of it is built.
    "streamflow",
    *(column for _, _, column in CHMU_COLUMNS),
)
"""The header of a series file."""

_GAUGE = r"camelscz_([0-9A-Z]{8})"
CAMELS_CZ = CamelsData(
    name="CAMELS-CZ",
    # Read at each call: a test pins others.
    releases=lambda: RELEASES,
    refused=REFUSED,
    file=re.compile(r"CAMELS-CZ\.zip"),
    concept_record="17338510",
    gauge=re.compile(_GAUGE),
    series_files={
        "daily": re.compile(rf"(?:^|/)timeseries/csv/{_FOLDER}/{_GAUGE}\.csv")
    },
    series_headers={"daily": SERIES_HEADER},
    code_table=re.compile(rf"(?:^|/)shapefiles/{_FOLDER}/camelscz_basin_shapes\.dbf"),
)
"""ČHMÚ's CAMELS-CZ: a daily file per gauge with both forcings."""
