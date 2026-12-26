"""
The registry of variables (ADR-043): what each variable of Obserwator's data is.

One `Variable` per id the datasets hold (``DatasetDescriptor.variables``): its
``unit``, the string every file of Obserwator already carries (the CSV header
``Q [m3/s]``, the Parquet metadata, ``obserwator-series-export/1``, ``series.json``),
the UCUM code of that unit (None where UCUM has none), the CF standard name where one
fits, the kinds of station that measure it, its label and definition (messages in
English and Polish, ADR-006) and each provider's own codes of it, by the datasets
whose files or answers carry them. The parsers read their tables of a provider's
codes from here (`source_codes`) instead of writing them a second time.
`list_variables` publishes the registry as ``obserwator-variables/1`` (the command
``variables list``); a new variable is a new entry, additive within ``/1`` (Nogat
ECO-085). The datasets' ``variable_notes`` stay: they say what one dataset's column is
in its source, the registry what the variable is.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import ClassVar

from obserwator.datasets import Kind
from obserwator.exceptions import ObserwatorValidationError
from obserwator.messages import message

__all__ = [
    "SourceCode",
    "Variable",
    "VariablesDocument",
    "get_variable",
    "list_variables",
    "source_codes",
    "variables",
]


@dataclass(frozen=True)
class SourceCode:
    """
    A provider's own code of a variable, in the files or answers of some datasets.

    Attributes
    ----------
    code : str
        The code as the provider writes it: an element (ČHMÚ's ``SRA``), a column or
        field (IMGW-PIB's ``SMDB``, ``stan_wody``), a series (``TH``), a symbol of an
        API (Gdańskie Wody's ``rain``). A code that the value of another field of its
        row qualifies is written ``<code>[<field>=<value>,…]`` (IMGW-PIB's monthly
        ``MCSTAN[MCWSKEX=1]``).
    datasets : tuple of str
        Keys of the datasets whose files or answers name the variable by it: one code
        may be another variable in another dataset of the provider (ČHMÚ's ``T`` is
        the daily mean in ``cz.chmu.meteo_daily`` and the air temperature of ten
        minutes in ``cz.chmu.meteo_current``).
    """

    code: str
    datasets: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Variable:
    """
    One variable of the registry (an entry of ``obserwator-variables/1``).

    Attributes
    ----------
    id : str
        Its id in every dataset, series and file (``H``, ``Q``, ``snow_cover``).
    unit : str
        The unit string the files carry, unchanged (``degC``, ``m3/s``, ``l/s``).
    ucum : str or None
        The UCUM code of that unit (``Cel`` for ``degC``, ``L/s`` for ``l/s``); None
        where UCUM has none (``okta``, an occurrence ``0/1``).
    standard_name : str or None
        The CF standard name (CF standard name table, version 95) of the quantity,
        where one fits; None (left out of the document) where none does.
    kinds : tuple of str
        The kinds of station that measure it, in ``hydro``, ``meteo``,
        ``groundwater`` order (a water temperature: ``hydro`` and ``groundwater``).
    label : str
        Its short name for a heading, a legend or a list, without the unit (``sea level``): a catalog message in both languages, as the definition.
    definition : str
        What the variable is: a catalog message, English by default, Polish with
        ``lang="pl"`` (ADR-006).
    providers : Mapping of str to tuple of SourceCode
        Each provider's own codes of it, by provider id (`obserwator.datasets.
        providers`); a provider whose files carry the id itself, or a value Obserwator
        derives (PIG-PIB's ``H_asl``), has none.
    """

    id: str
    unit: str
    ucum: str | None
    standard_name: str | None = field(default=None, metadata={"omit_none": True})
    kinds: tuple[Kind, ...]
    label: str
    definition: str
    providers: Mapping[str, tuple[SourceCode, ...]]


@dataclass(frozen=True)
class VariablesDocument:
    """
    The registry of variables as a document: ``obserwator-variables/1`` (ADR-043).

    Attributes
    ----------
    variables : tuple of Variable
        Every variable of the registry, in its order.
    """

    SCHEMA: ClassVar[str] = "obserwator-variables/1"

    variables: tuple[Variable, ...]


_HYDRO: tuple[Kind, ...] = ("hydro",)
_METEO: tuple[Kind, ...] = ("meteo",)
_GROUNDWATER: tuple[Kind, ...] = ("groundwater",)
_WATER: tuple[Kind, ...] = ("hydro", "groundwater")
_SEA: tuple[Kind, ...] = ("sea",)
_AIR: tuple[Kind, ...] = ("meteo", "sea")
# The datasets whose files or answers name a variable by a provider's own code.
_IMGW_HYDRO_DAILY = "pl.imgw.hydro_daily"
_IMGW_HYDRO_MONTHLY = "pl.imgw.hydro_monthly"
_IMGW_HYDRO_SEMIANNUAL = "pl.imgw.hydro_semiannual"
_IMGW_CLIMATE = "pl.imgw.meteo_climate_daily"
_IMGW_PRECIP = "pl.imgw.meteo_precip_daily"
_IMGW_SYNOP = "pl.imgw.meteo_synop_daily"
_IMGW_SYNOP_TERMS = "pl.imgw.meteo_synop_terms"
_IMGW_HYDRO_CURRENT = "pl.imgw.hydro_current"
_IMGW_METEO_CURRENT = "pl.imgw.meteo_current"
_IMGW_OPERATIONAL = "pl.imgw.hydro_operational"
_IMGW_TELEMETRY = "pl.imgw.hydro_telemetry"
_IMGW_PMAXTP = "pl.imgw.pmaxtp"
_CHMU_HYDRO_DAILY = "cz.chmu.hydro_daily"
_CHMU_METEO_DAILY = "cz.chmu.meteo_daily"
_CHMU_GROUNDWATER_DAILY = "cz.chmu.groundwater_daily"
_CHMU_GROUNDWATER_WEEKLY = "cz.chmu.groundwater_weekly"
_CHMU_NOW = ("cz.chmu.hydro_recent", "cz.chmu.hydro_current")
_CHMU_HOURLY = "cz.chmu.hydro_hourly"
_CHMU_METEO_CURRENT = "cz.chmu.meteo_current"
_PIG_READINGS = "pl.pig.groundwater_readings"
_PIG_OPERATIONAL = "pl.pig.groundwater_operational"
_PIG_LOGGER = "pl.pig.groundwater_logger"
_GDANSKIEWODY = "pl.gdanskiewody.measurements"
_EOBS = "pl.camels.forcing_eobs_daily"
_G2DC = "pl.camels.forcing_g2dc_daily"
_SIMULATIONS = "pl.camels.simulations_daily"
# Copernicus Marine's three collections of the fixed platforms' files (ADR-047): every
# one names its parameters by the In Situ TAC's codes.
_CMEMS = ("eu.cmems.latest", "eu.cmems.monthly", "eu.cmems.history")
# The two of them the series of the wind reads (ADR-075).
_CMEMS_SERIES = ("eu.cmems.monthly", "eu.cmems.history")
# SMHI's metobs (ADR-048 D4): a parameter's number, in its archive of hourly or daily
# values, and of a daily one in its last four months (the hourly ones' last months wait
# for the hourly series, decided 2026-12-08); hydroobs: a parameter's
# number in its archive of daily or 15-minute values.
_SMHI_HOURLY = "se.smhi.meteo_hourly_archive"
_SMHI_DAILY = "se.smhi.meteo_daily_archive"
_SMHI_RECENT = "se.smhi.meteo_recent"
_SMHI_HOURS = (_SMHI_HOURLY,)
_SMHI_DAYS = (_SMHI_DAILY, _SMHI_RECENT)
_SMHI_HYDRO_DAILY = "se.smhi.hydro_daily_archive"
_SMHI_HYDRO_QUARTER = "se.smhi.hydro_quarter_archive"
# Syke (ADR-048 D4): a quantity's code (``Suure``) in its daily year files.
_SYKE_LEVEL = "fi.syke.level_daily"
_SYKE_DISCHARGE = "fi.syke.discharge_daily"
_SYKE_TEMPERATURE = "fi.syke.temperature_daily"
# FMI (ADR-048 D4): a parameter's name in a station's year of daily values.
_FMI_DAILY = "fi.fmi.daily_archive"
_FORCINGS = (_EOBS, _G2DC)
# ČHMÚ's CAMELS-CZ (ADR-073): both daily series read one file of a gauge.
_ERA5_LAND = "cz.camelschmu.forcing_era5land_daily"
_CAMELS_CZ_CHMU = "cz.camelschmu.forcing_chmu_daily"
_SYNOP_DAILY = (_IMGW_CLIMATE, _IMGW_SYNOP)
_PRECIP_DAILY = (_IMGW_CLIMATE, _IMGW_PRECIP, _IMGW_SYNOP)
# CF standard names (CF standard name table, version 95).
_LEVEL = "water_surface_height_above_reference_datum"
_DISCHARGE = "water_volume_transport_in_river_channel"
_AIR_TEMPERATURE = "air_temperature"
_PRECIPITATION = "lwe_thickness_of_precipitation_amount"

Codes = tuple[tuple[str, tuple[str, ...] | str], ...]
"""Codes of one provider: ``(code, dataset or datasets)`` pairs."""


def _variable(
    id_: str,
    unit: str,
    ucum: str | None,
    kinds: tuple[Kind, ...],
    label: str,
    definition: str,
    *,
    standard_name: str | None = None,
    providers: Mapping[str, Codes] | None = None,
) -> Variable:
    """An entry of the registry; ``providers`` as ``(code, datasets)`` pairs."""
    return Variable(
        id=id_,
        unit=unit,
        ucum=ucum,
        standard_name=standard_name,
        kinds=kinds,
        label=label,
        definition=definition,
        providers=MappingProxyType(
            {
                provider: tuple(
                    SourceCode(code, (keys,) if isinstance(keys, str) else keys)
                    for code, keys in codes
                )
                for provider, codes in (providers or {}).items()
            }
        ),
    )


def _monthly(field_: str, indicator: int) -> str:
    """A field of IMGW-PIB's monthly files at an extremum indicator (MCWSKEX)."""
    return f"{field_}[MCWSKEX={indicator}]"


def _semiannual(quantity: str, indicator: int) -> str:
    """PLWLKS of IMGW-PIB's half-year files at a quantity and an extremum indicator."""
    return f"PLWLKS[PLRDZW={quantity},PLWSKEX={indicator}]"


def _statistics(
    id_: str,
    unit: str,
    ucum: str,
    field_: str,
    labels: tuple[str, str, str],
    definitions: tuple[str, str, str],
    standard_name: str | None,
) -> tuple[Variable, ...]:
    """The minimum, mean and maximum of IMGW-PIB's monthly and half-year files."""
    return tuple(
        _variable(
            f"{id_}_{statistic}",
            unit,
            ucum,
            _HYDRO,
            label,
            definition,
            standard_name=standard_name,
            providers={
                "IMGW": (
                    (_monthly(field_, indicator), _IMGW_HYDRO_MONTHLY),
                    (_semiannual(id_, indicator), _IMGW_HYDRO_SEMIANNUAL),
                )
            },
        )
        for statistic, indicator, label, definition in zip(
            ("min", "mean", "max"), (1, 2, 3), labels, definitions, strict=True
        )
    )


def _synop(
    id_: str, unit: str, ucum: str | None, code: str, label: str, definition: str
) -> Variable:
    """A variable of IMGW-PIB's daily synoptic data alone, by its code."""
    return _variable(
        id_,
        unit,
        ucum,
        _METEO,
        label,
        definition,
        providers={"IMGW": ((code, _IMGW_SYNOP),)},
    )


def _of_the_day(
    id_: str, unit: str, label: str, quantity: str, standard_name: str, column: str
) -> tuple[Variable, ...]:
    """The mean, the least and the greatest hour of a day of a quantity of ERA5-Land."""
    return tuple(
        _variable(
            f"{id_}{suffix}",
            unit,
            unit if unit != "degC" else "Cel",
            _METEO,
            named,
            message("variables.of_the_day", quantity=quantity, statistic=statistic),
            standard_name=standard_name,
            providers={
                "CAMELSCHMU": ((f"{column}_{name}_ERA5_LAND", _ERA5_LAND),),
            },
        )
        for suffix, name, named, statistic in (
            ("", "mean", label, message("variables.day_mean")),
            (
                "_min",
                "min",
                message("variable_labels.day_least", quantity=label),
                message("variables.day_least"),
            ),
            (
                "_max",
                "max",
                message("variable_labels.day_greatest", quantity=label),
                message("variables.day_greatest"),
            ),
        )
    )


_REGISTRY: tuple[Variable, ...] = (
    # --- hydrology ------------------------------------------------------------------
    _variable(
        "H",
        "cm",
        "cm",
        _HYDRO,
        message("variable_labels.water_level"),
        message("variables.water_level"),
        standard_name=_LEVEL,
        providers={
            "IMGW": (
                ("COSTAN", _IMGW_HYDRO_DAILY),
                ("stan_wody", _IMGW_HYDRO_CURRENT),
                ("status/data", _IMGW_OPERATIONAL),
                ("B00020S", _IMGW_TELEMETRY),
            ),
            "CHMU": (
                ("HD", _CHMU_HYDRO_DAILY),
                ("H", _CHMU_NOW),
                ("HH", _CHMU_HOURLY),
            ),
            "SMHI": (("3", _SMHI_HYDRO_DAILY),),
            "SYKE": (("W", _SYKE_LEVEL),),
        },
    ),
    _variable(
        "Q",
        "m3/s",
        "m3/s",
        _HYDRO,
        message("variable_labels.discharge"),
        message("variables.discharge"),
        standard_name=_DISCHARGE,
        providers={
            "IMGW": (
                ("COPRZP", _IMGW_HYDRO_DAILY),
                ("przeplyw", _IMGW_HYDRO_CURRENT),
                ("discharge", _IMGW_OPERATIONAL),
                ("B00050S", _IMGW_TELEMETRY),
            ),
            "CHMU": (
                ("QD", _CHMU_HYDRO_DAILY),
                ("Q", _CHMU_NOW),
                ("QH", _CHMU_HOURLY),
            ),
            "GDANSKIEWODY": (("flow", _GDANSKIEWODY),),
            "SMHI": (("1", _SMHI_HYDRO_DAILY), ("2", _SMHI_HYDRO_QUARTER)),
            "SYKE": (("Q", _SYKE_DISCHARGE),),
        },
    ),
    _variable(
        "T",
        "degC",
        "Cel",
        ("hydro", "groundwater", "sea"),
        message("variable_labels.water_temperature"),
        message("variables.water_temperature"),
        providers={
            "IMGW": (
                ("COPTMP", _IMGW_HYDRO_DAILY),
                ("temperatura_wody", _IMGW_HYDRO_CURRENT),
                ("water-temperature", _IMGW_OPERATIONAL),
                ("B00100S", _IMGW_TELEMETRY),
            ),
            "CHMU": (
                ("TD", (_CHMU_HYDRO_DAILY, _CHMU_GROUNDWATER_DAILY)),
                ("TH", _CHMU_NOW),
                ("TT", _CHMU_GROUNDWATER_WEEKLY),
            ),
            "GDANSKIEWODY": (("watertemp", _GDANSKIEWODY),),
            "PIG": (("Temperature", _PIG_LOGGER),),
            "CMEMS": (("TEMP", _CMEMS),),
            "SMHI": (("4", _SMHI_HYDRO_DAILY),),
            "SYKE": (("T", _SYKE_TEMPERATURE),),
        },
    ),
    *_statistics(
        "H",
        "cm",
        "cm",
        "MCSTAN",
        (
            message("variable_labels.water_level_min"),
            message("variable_labels.water_level_mean"),
            message("variable_labels.water_level_max"),
        ),
        (
            message("variables.water_level_min"),
            message("variables.water_level_mean"),
            message("variables.water_level_max"),
        ),
        _LEVEL,
    ),
    *_statistics(
        "Q",
        "m3/s",
        "m3/s",
        "MCPRZP",
        (
            message("variable_labels.discharge_min"),
            message("variable_labels.discharge_mean"),
            message("variable_labels.discharge_max"),
        ),
        (
            message("variables.discharge_min"),
            message("variables.discharge_mean"),
            message("variables.discharge_max"),
        ),
        _DISCHARGE,
    ),
    *_statistics(
        "T",
        "degC",
        "Cel",
        "MCPTMP",
        (
            message("variable_labels.water_temperature_min"),
            message("variable_labels.water_temperature_mean"),
            message("variable_labels.water_temperature_max"),
        ),
        (
            message("variables.water_temperature_min"),
            message("variables.water_temperature_mean"),
            message("variables.water_temperature_max"),
        ),
        None,
    ),
    _variable(
        "H_asl",
        "m",
        "m",
        _WATER,
        message("variable_labels.water_level_asl"),
        message("variables.water_level_asl"),
        providers={
            "CHMU": (
                ("HD", _CHMU_GROUNDWATER_DAILY),
                ("HT", _CHMU_GROUNDWATER_WEEKLY),
            ),
            "GDANSKIEWODY": (("water", _GDANSKIEWODY),),
        },
    ),
    _variable(
        "spring_yield",
        "l/s",
        "L/s",
        _GROUNDWATER,
        message("variable_labels.spring_yield"),
        message("variables.spring_yield"),
        providers={
            "CHMU": (
                ("YD", _CHMU_GROUNDWATER_DAILY),
                ("YT", _CHMU_GROUNDWATER_WEEKLY),
            ),
            "PIG": (("WYDAJNOSC", _PIG_READINGS),),
        },
    ),
    _variable(
        "depth_to_water",
        "m",
        "m",
        _GROUNDWATER,
        message("variable_labels.depth_to_water"),
        message("variables.depth_to_water"),
        standard_name="water_table_depth",
        providers={
            "PIG": (
                ("GLEBOKOSC_ZWIERCIADLA", _PIG_READINGS),
                ("VALUE", _PIG_OPERATIONAL),
            )
        },
    ),
    # --- meteorology ----------------------------------------------------------------
    _variable(
        "Tair",
        "degC",
        "Cel",
        _METEO,
        message("variable_labels.air_temperature"),
        message("variables.air_temperature"),
        standard_name=_AIR_TEMPERATURE,
        providers={
            "IMGW": (
                ("TEMP", _IMGW_SYNOP_TERMS),
                ("temperatura_powietrza", _IMGW_METEO_CURRENT),
            ),
            "CHMU": (("T", _CHMU_METEO_CURRENT),),
            "GDANSKIEWODY": (("temp", _GDANSKIEWODY),),
            "SMHI": (("1", _SMHI_HOURS),),
        },
    ),
    _variable(
        "Tmax",
        "degC",
        "Cel",
        _METEO,
        message("variable_labels.air_temperature_max"),
        message("variables.air_temperature_max"),
        standard_name=_AIR_TEMPERATURE,
        providers={
            "IMGW": (("TMAX", _SYNOP_DAILY),),
            "CHMU": (("TMA", _CHMU_METEO_DAILY),),
            "CAMELS": (("maximum_temperature_mean", _FORCINGS),),
            "CAMELSCHMU": (
                ("temperature_2m_max_ERA5_LAND", _ERA5_LAND),
                ("temperature_2m_max_CHMI", _CAMELS_CZ_CHMU),
            ),
            "SMHI": (("20", _SMHI_DAYS),),
            "FMI": (("tmax", _FMI_DAILY),),
        },
    ),
    _variable(
        "Tmin",
        "degC",
        "Cel",
        _METEO,
        message("variable_labels.air_temperature_min"),
        message("variables.air_temperature_min"),
        standard_name=_AIR_TEMPERATURE,
        providers={
            "IMGW": (("TMIN", _SYNOP_DAILY),),
            "CHMU": (("TMI", _CHMU_METEO_DAILY),),
            "CAMELS": (("minimum_temperature_mean", _FORCINGS),),
            "CAMELSCHMU": (
                ("temperature_2m_min_ERA5_LAND", _ERA5_LAND),
                ("temperature_2m_min_CHMI", _CAMELS_CZ_CHMU),
            ),
            "SMHI": (("19", _SMHI_DAYS),),
            "FMI": (("tmin", _FMI_DAILY),),
        },
    ),
    _variable(
        "Tmean",
        "degC",
        "Cel",
        _METEO,
        message("variable_labels.air_temperature_mean"),
        message("variables.air_temperature_mean"),
        standard_name=_AIR_TEMPERATURE,
        providers={
            "IMGW": (("STD", _SYNOP_DAILY),),
            "CHMU": (("T", _CHMU_METEO_DAILY),),
            "CAMELS": (("temperature_mean", _EOBS),),
            "CAMELSCHMU": (
                ("temperature_2m_mean_ERA5_LAND", _ERA5_LAND),
                ("temperature_2m_mean_CHMI", _CAMELS_CZ_CHMU),
            ),
            "SMHI": (("2", _SMHI_DAYS),),
            "FMI": (("tday", _FMI_DAILY),),
        },
    ),
    _variable(
        "Tground",
        "degC",
        "Cel",
        _METEO,
        message("variable_labels.ground_temperature_min"),
        message("variables.ground_temperature_min"),
        standard_name=_AIR_TEMPERATURE,
        providers={"IMGW": (("TMNG", _SYNOP_DAILY),)},
    ),
    _variable(
        "P",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.precipitation"),
        message("variables.precipitation"),
        standard_name=_PRECIPITATION,
        providers={
            "IMGW": (
                ("SMDB", _PRECIP_DAILY),
                ("opad_10min", _IMGW_METEO_CURRENT),
            ),
            "CHMU": (
                ("SRA", _CHMU_METEO_DAILY),
                ("SRA10M", _CHMU_METEO_CURRENT),
            ),
            "GDANSKIEWODY": (("rain", _GDANSKIEWODY),),
            "CAMELS": (("precipitation_mean", _FORCINGS),),
            "CAMELSCHMU": (
                ("total_precipitation_sum_ERA5_LAND", _ERA5_LAND),
                ("total_precipitation_sum_CHMI", _CAMELS_CZ_CHMU),
            ),
            "SMHI": (("5", _SMHI_DAYS), ("7", _SMHI_HOURS)),
            "FMI": (("rrday", _FMI_DAILY),),
        },
    ),
    _variable(
        "P_day",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.precipitation_day"),
        message("variables.precipitation_day"),
        standard_name=_PRECIPITATION,
        providers={"IMGW": (("WODZ", _IMGW_SYNOP),)},
    ),
    _variable(
        "P_night",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.precipitation_night"),
        message("variables.precipitation_night"),
        standard_name=_PRECIPITATION,
        providers={"IMGW": (("WONO", _IMGW_SYNOP),)},
    ),
    _variable(
        "P_6h",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.precipitation_6h"),
        message("variables.precipitation_6h"),
        standard_name=_PRECIPITATION,
        providers={"IMGW": (("WO6G", _IMGW_SYNOP_TERMS),)},
    ),
    _variable(
        "snow_cover",
        "cm",
        "cm",
        _METEO,
        message("variable_labels.snow_cover"),
        message("variables.snow_cover"),
        standard_name="surface_snow_thickness",
        providers={
            "IMGW": (("PKSN", _PRECIP_DAILY),),
            "CHMU": (("SCE", _CHMU_METEO_DAILY),),
            "SMHI": (("8", _SMHI_DAYS),),
            "FMI": (("snow", _FMI_DAILY),),
        },
    ),
    _variable(
        "fresh_snow",
        "cm",
        "cm",
        _METEO,
        message("variable_labels.fresh_snow"),
        message("variables.fresh_snow"),
        standard_name="thickness_of_snowfall_amount",
        providers={
            "IMGW": (("HSS", _IMGW_PRECIP),),
            "CHMU": (("SNO", _CHMU_METEO_DAILY),),
        },
    ),
    _synop(
        "snow_water_equivalent",
        "mm/cm",
        "mm/cm",
        "RWSN",
        message("variable_labels.snow_water_equivalent"),
        message("variables.snow_water_equivalent"),
    ),
    _variable(
        "sunshine",
        "h",
        "h",
        _METEO,
        message("variable_labels.sunshine"),
        message("variables.sunshine"),
        standard_name="duration_of_sunshine",
        providers={
            "IMGW": (("USL", _IMGW_SYNOP),),
            "SMHI": (("10", _SMHI_HOURS),),
        },
    ),
    _synop(
        "rain_duration",
        "h",
        "h",
        "DESZ",
        message("variable_labels.rain_duration"),
        message("variables.rain_duration"),
    ),
    _synop(
        "snowfall_duration",
        "h",
        "h",
        "SNEG",
        message("variable_labels.snowfall_duration"),
        message("variables.snowfall_duration"),
    ),
    _synop(
        "sleet_duration",
        "h",
        "h",
        "DISN",
        message("variable_labels.sleet_duration"),
        message("variables.sleet_duration"),
    ),
    _synop(
        "hail_duration",
        "h",
        "h",
        "GRAD",
        message("variable_labels.hail_duration"),
        message("variables.hail_duration"),
    ),
    _synop(
        "fog_duration",
        "h",
        "h",
        "MGLA",
        message("variable_labels.fog_duration"),
        message("variables.fog_duration"),
    ),
    _synop(
        "mist_duration",
        "h",
        "h",
        "ZMGL",
        message("variable_labels.mist_duration"),
        message("variables.mist_duration"),
    ),
    _synop(
        "rime_duration",
        "h",
        "h",
        "SADZ",
        message("variable_labels.rime_duration"),
        message("variables.rime_duration"),
    ),
    _synop(
        "glaze_duration",
        "h",
        "h",
        "GOLO",
        message("variable_labels.glaze_duration"),
        message("variables.glaze_duration"),
    ),
    _synop(
        "drifting_snow_duration",
        "h",
        "h",
        "ZMNI",
        message("variable_labels.drifting_snow_duration"),
        message("variables.drifting_snow_duration"),
    ),
    _synop(
        "blowing_snow_duration",
        "h",
        "h",
        "ZMWS",
        message("variable_labels.blowing_snow_duration"),
        message("variables.blowing_snow_duration"),
    ),
    _synop(
        "haze_duration",
        "h",
        "h",
        "ZMET",
        message("variable_labels.haze_duration"),
        message("variables.haze_duration"),
    ),
    _synop(
        "wind_10_duration",
        "h",
        "h",
        "FF10",
        message("variable_labels.wind_10_duration"),
        message("variables.wind_10_duration"),
    ),
    _synop(
        "wind_15_duration",
        "h",
        "h",
        "FF15",
        message("variable_labels.wind_15_duration"),
        message("variables.wind_15_duration"),
    ),
    _synop(
        "thunderstorm_duration",
        "h",
        "h",
        "BRZA",
        message("variable_labels.thunderstorm_duration"),
        message("variables.thunderstorm_duration"),
    ),
    _synop(
        "dew_duration",
        "h",
        "h",
        "ROSA",
        message("variable_labels.dew_duration"),
        message("variables.dew_duration"),
    ),
    _synop(
        "hoarfrost_duration",
        "h",
        "h",
        "SZRO",
        message("variable_labels.hoarfrost_duration"),
        message("variables.hoarfrost_duration"),
    ),
    _synop(
        "snow_cover_occurrence",
        "0/1",
        None,
        "DZPS",
        message("variable_labels.snow_cover_occurrence"),
        message("variables.snow_cover_occurrence"),
    ),
    _synop(
        "lightning_occurrence",
        "0/1",
        None,
        "DZBL",
        message("variable_labels.lightning_occurrence"),
        message("variables.lightning_occurrence"),
    ),
    _synop(
        "isotherm_lower",
        "cm",
        "cm",
        "IZD",
        message("variable_labels.isotherm_lower"),
        message("variables.isotherm_lower"),
    ),
    _synop(
        "isotherm_upper",
        "cm",
        "cm",
        "IZG",
        message("variable_labels.isotherm_upper"),
        message("variables.isotherm_upper"),
    ),
    _synop(
        "actinometry",
        "J/cm2",
        "J/cm2",
        "AKTN",
        message("variable_labels.actinometry"),
        message("variables.actinometry"),
    ),
    _synop(
        "cloud_cover",
        "okta",
        None,
        "NOS",
        message("variable_labels.cloud_cover"),
        message("variables.cloud_cover"),
    ),
    _variable(
        "wind_speed",
        "m/s",
        "m/s",
        _AIR,
        message("variable_labels.wind_speed"),
        message("variables.wind_speed"),
        standard_name="wind_speed",
        providers={
            "IMGW": (
                ("FWS", _IMGW_SYNOP),
                ("FWR", _IMGW_SYNOP_TERMS),
                ("wiatr_srednia_predkosc", _IMGW_METEO_CURRENT),
            ),
            "CHMU": (("F", _CHMU_METEO_CURRENT),),
            "GDANSKIEWODY": (("windlevel", _GDANSKIEWODY),),
            "CAMELS": (("wind_speed_mean", _FORCINGS),),
            "CMEMS": (("WSPD", _CMEMS_SERIES),),
            "SMHI": (("4", _SMHI_HOURS),),
        },
    ),
    _variable(
        "wind_direction",
        "deg",
        "deg",
        _AIR,
        message("variable_labels.wind_direction"),
        message("variables.wind_direction"),
        standard_name="wind_from_direction",
        providers={
            "IMGW": (
                ("KRWR", _IMGW_SYNOP_TERMS),
                ("wiatr_kierunek", _IMGW_METEO_CURRENT),
            ),
            "CHMU": (("D", _CHMU_METEO_CURRENT),),
            "GDANSKIEWODY": (("winddir", _GDANSKIEWODY),),
            "CMEMS": (("WDIR", _CMEMS_SERIES),),
            "SMHI": (("3", _SMHI_HOURS),),
        },
    ),
    _variable(
        "wind_variable",
        "0/1",
        None,
        _METEO,
        message("variable_labels.wind_variable"),
        message("variables.wind_variable"),
        providers={"IMGW": (("KRWR=999", _IMGW_SYNOP_TERMS),)},
    ),
    # The depth ``DEPH`` of the level of ``WSPD``, turned upwards (ADR-075).
    _variable(
        "wind_height",
        "m",
        "m",
        _SEA,
        message("variable_labels.wind_height"),
        message("variables.wind_height"),
        standard_name="height",
        providers={"CMEMS": (("DEPH[WSPD]", _CMEMS_SERIES),)},
    ),
    # ADR-048 D4: SMHI's and FMI's gusts; FMI's code comes with its adapter.
    _variable(
        "wind_gust",
        "m/s",
        "m/s",
        _METEO,
        message("variable_labels.wind_gust"),
        message("variables.wind_gust"),
        standard_name="wind_speed_of_gust",
        providers={
            "IMGW": (("PORW", _IMGW_SYNOP_TERMS),),
            "SMHI": (("21", _SMHI_HOURS),),
        },
    ),
    _variable(
        "vapour_pressure",
        "hPa",
        "hPa",
        _METEO,
        message("variable_labels.vapour_pressure"),
        message("variables.vapour_pressure"),
        standard_name="water_vapor_partial_pressure_in_air",
        providers={"IMGW": (("CPW", _IMGW_SYNOP),)},
    ),
    _variable(
        "humidity",
        "%",
        "%",
        _METEO,
        message("variable_labels.humidity"),
        message("variables.humidity"),
        standard_name="relative_humidity",
        providers={
            "IMGW": (
                ("WLGS", _IMGW_SYNOP),
                ("WLGW", _IMGW_SYNOP_TERMS),
                ("wilgotnosc_wzgledna", _IMGW_METEO_CURRENT),
            ),
            "CHMU": (("H", _CHMU_METEO_CURRENT),),
            "GDANSKIEWODY": (("humidity", _GDANSKIEWODY),),
            "CAMELS": (("relative_humidity_mean", _FORCINGS),),
            "SMHI": (("6", _SMHI_HOURS),),
        },
    ),
    # ADR-048 D4: SMHI's dew point.
    _variable(
        "dew_point",
        "degC",
        "Cel",
        _METEO,
        message("variable_labels.dew_point"),
        message("variables.dew_point"),
        standard_name="dew_point_temperature",
        providers={
            "IMGW": (("TPTR", _IMGW_SYNOP_TERMS),),
            "CAMELSCHMU": (("dewpoint_temperature_2m_mean_ERA5_LAND", _ERA5_LAND),),
            "SMHI": (("39", _SMHI_HOURS),),
        },
    ),
    _variable(
        "pressure_station",
        "hPa",
        "hPa",
        _METEO,
        message("variable_labels.pressure_station"),
        message("variables.pressure_station"),
        standard_name="surface_air_pressure",
        providers={
            "IMGW": (("PPPS", (_IMGW_SYNOP, _IMGW_SYNOP_TERMS)),),
            "CHMU": (("P", _CHMU_METEO_CURRENT),),
        },
    ),
    _variable(
        "pressure_sea",
        "hPa",
        "hPa",
        _METEO,
        message("variable_labels.pressure_sea"),
        message("variables.pressure_sea"),
        standard_name="air_pressure_at_mean_sea_level",
        providers={
            "IMGW": (("PPPM", _IMGW_SYNOP),),
            "CAMELS": (("sea_level_air_pressure_mean", _EOBS),),
            "SMHI": (("9", _SMHI_HOURS),),
        },
    ),
    _variable(
        "pressure",
        "hPa",
        "hPa",
        _METEO,
        message("variable_labels.air_pressure"),
        message("variables.air_pressure"),
        standard_name="air_pressure",
        providers={"GDANSKIEWODY": (("pressure", _GDANSKIEWODY),)},
    ),
    _variable(
        "irradiance",
        "W/m2",
        "W/m2",
        _METEO,
        message("variable_labels.irradiance"),
        message("variables.irradiance"),
        standard_name="surface_downwelling_shortwave_flux_in_air",
        providers={
            "GDANSKIEWODY": (("sun", _GDANSKIEWODY),),
            "CAMELS": (("radiation_global_mean", _EOBS),),
        },
    ),
    # --- PMAXTP (IMGW-PIB): the keys of a cell's answer ----------------------------------
    _variable(
        "ks",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.pmaxtp_ks"),
        message("variables.pmaxtp_ks"),
        providers={"IMGW": (("ks", _IMGW_PMAXTP),)},
    ),
    _variable(
        "sg",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.pmaxtp_sg"),
        message("variables.pmaxtp_sg"),
        providers={"IMGW": (("sg", _IMGW_PMAXTP),)},
    ),
    _variable(
        "rb",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.pmaxtp_rb"),
        message("variables.pmaxtp_rb"),
        providers={"IMGW": (("rb", _IMGW_PMAXTP),)},
    ),
    # --- a catchment's series (CAMELS-PL, ADR-036) --------------------------------------
    _variable(
        "P_min",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.precipitation_min"),
        message("variables.precipitation_min"),
        standard_name=_PRECIPITATION,
        providers={"CAMELS": (("precipitation_min", _FORCINGS),)},
    ),
    _variable(
        "P_max",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.precipitation_max"),
        message("variables.precipitation_max"),
        standard_name=_PRECIPITATION,
        providers={"CAMELS": (("precipitation_max", _FORCINGS),)},
    ),
    _variable(
        "P_sd",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.precipitation_sd"),
        message("variables.precipitation_sd"),
        providers={"CAMELS": (("precipitation_stdev", _FORCINGS),)},
    ),
    _variable(
        "q_lstm",
        "mm",
        "mm",
        _HYDRO,
        message("variable_labels.specific_discharge_lstm"),
        message("variables.specific_discharge_lstm"),
        providers={"CAMELS": (("discharge_spec_sim_lstm", _SIMULATIONS),)},
    ),
    _variable(
        "Q_lstm",
        "m3/s",
        "m3/s",
        _HYDRO,
        message("variable_labels.discharge_lstm"),
        message("variables.discharge_lstm"),
        standard_name=_DISCHARGE,
        providers={"CAMELS": (("discharge_vol_sim_lstm", _SIMULATIONS),)},
    ),
    _variable(
        "q_lstm_sd",
        "mm",
        "mm",
        _HYDRO,
        message("variable_labels.specific_discharge_lstm_sd"),
        message("variables.specific_discharge_lstm_sd"),
        providers={"CAMELS": (("discharge_spec_sim_lstm_ensemble_std", _SIMULATIONS),)},
    ),
    _variable(
        "q_hbv",
        "mm",
        "mm",
        _HYDRO,
        message("variable_labels.specific_discharge_hbv"),
        message("variables.specific_discharge_hbv"),
        providers={"CAMELS": (("discharge_spec_sim_hbv", _SIMULATIONS),)},
    ),
    _variable(
        "Q_hbv",
        "m3/s",
        "m3/s",
        _HYDRO,
        message("variable_labels.discharge_hbv"),
        message("variables.discharge_hbv"),
        standard_name=_DISCHARGE,
        providers={"CAMELS": (("discharge_vol_sim_hbv", _SIMULATIONS),)},
    ),
    _variable(
        "q_hbv_sd",
        "mm",
        "mm",
        _HYDRO,
        message("variable_labels.specific_discharge_hbv_sd"),
        message("variables.specific_discharge_hbv_sd"),
        providers={"CAMELS": (("discharge_spec_sim_hbv_ensemble_std", _SIMULATIONS),)},
    ),
    _variable(
        "PET_hargreaves",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.pet_hargreaves"),
        message("variables.pet_hargreaves"),
        providers={"CAMELS": (("pet_hargreaves", _SIMULATIONS),)},
    ),
    _variable(
        "PET_penman",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.pet_penman"),
        message("variables.pet_penman"),
        providers={
            "CAMELS": (("pet_penman", _SIMULATIONS),),
            "CAMELSCHMU": (
                (
                    "potential_evaporation_sum_FAO_PENMAN_MONTEITH_ERA5_LAND",
                    _ERA5_LAND,
                ),
                ("potential_evaporation_sum_FAO_PENMAN_MONTEITH_CHMI", _CAMELS_CZ_CHMU),
            ),
        },
    ),
    # --- a catchment's hours of ERA5-Land by day (CAMELS-CZ, ADR-073) --------------------
    _variable(
        "PET_era5_land",
        "mm",
        "mm",
        _METEO,
        message("variable_labels.pet_era5_land"),
        message("variables.pet_era5_land"),
        providers={
            "CAMELSCHMU": (("potential_evaporation_sum_ERA5_LAND", _ERA5_LAND),)
        },
    ),
    *_of_the_day(
        "SWE",
        "mm",
        message("variable_labels.snow_water"),
        message("variables.snow_water"),
        "lwe_thickness_of_surface_snow_amount",
        "snow_depth_water_equivalent",
    ),
    *_of_the_day(
        "net_shortwave",
        "W/m2",
        message("variable_labels.net_shortwave"),
        message("variables.net_shortwave"),
        "surface_net_downward_shortwave_flux",
        "surface_net_solar_radiation",
    ),
    *_of_the_day(
        "net_longwave",
        "W/m2",
        message("variable_labels.net_longwave"),
        message("variables.net_longwave"),
        "surface_net_downward_longwave_flux",
        "surface_net_thermal_radiation",
    ),
    *_of_the_day(
        "surface_pressure",
        "kPa",
        message("variable_labels.surface_pressure"),
        message("variables.surface_pressure"),
        "surface_air_pressure",
        "surface_pressure",
    ),
    *_of_the_day(
        "dew_point",
        "degC",
        message("variable_labels.dew_point"),
        message("variables.dew_point_2m"),
        "dew_point_temperature",
        "dewpoint_temperature_2m",
    )[1:],
    *_of_the_day(
        "wind_east",
        "m/s",
        message("variable_labels.wind_east"),
        message("variables.wind_east"),
        "eastward_wind",
        "u_component_of_wind_10m",
    ),
    *_of_the_day(
        "wind_north",
        "m/s",
        message("variable_labels.wind_north"),
        message("variables.wind_north"),
        "northward_wind",
        "v_component_of_wind_10m",
    ),
    *(
        variable
        for layer, depth in enumerate(("0–7", "7–28", "28–100", "100–289"), start=1)
        for variable in _of_the_day(
            f"soil_water_{layer}",
            "m3/m3",
            message("variable_labels.soil_water", depth=depth),
            message("variables.soil_water", depth=depth),
            "volume_fraction_of_condensed_water_in_soil",
            f"volumetric_soil_water_layer_{layer}",
        )
    ),
    # Copernicus Marine's sea (ADR-047): the In Situ TAC's parameters of the fixed
    # platforms Obserwator reads, their units as the files give them (practical
    # salinity's „0.001” written PSU, its common name; it has no UCUM unit).
    _variable(
        "sea_level",
        "m",
        "m",
        _SEA,
        message("variable_labels.sea_level"),
        message("variables.sea_level"),
        standard_name=_LEVEL,
        providers={"CMEMS": (("SLEV", _CMEMS),)},
    ),
    _variable(
        "salinity",
        "PSU",
        None,
        _SEA,
        message("variable_labels.salinity"),
        message("variables.salinity"),
        standard_name="sea_water_practical_salinity",
        providers={"CMEMS": (("PSAL", _CMEMS),)},
    ),
    _variable(
        "current_speed",
        "m/s",
        "m/s",
        _SEA,
        message("variable_labels.current_speed"),
        message("variables.current_speed"),
        standard_name="sea_water_speed",
        providers={"CMEMS": (("HCSP", _CMEMS),)},
    ),
    _variable(
        "current_direction",
        "deg",
        "deg",
        _SEA,
        message("variable_labels.current_direction"),
        message("variables.current_direction"),
        standard_name="direction_of_sea_water_velocity",
        providers={"CMEMS": (("HCDT", _CMEMS),)},
    ),
    _variable(
        "current_east",
        "m/s",
        "m/s",
        _SEA,
        message("variable_labels.current_east"),
        message("variables.current_east"),
        standard_name="eastward_sea_water_velocity",
        providers={"CMEMS": (("EWCT", _CMEMS),)},
    ),
    _variable(
        "current_north",
        "m/s",
        "m/s",
        _SEA,
        message("variable_labels.current_north"),
        message("variables.current_north"),
        standard_name="northward_sea_water_velocity",
        providers={"CMEMS": (("NSCT", _CMEMS),)},
    ),
    _variable(
        "wave_height",
        "m",
        "m",
        _SEA,
        message("variable_labels.wave_height"),
        message("variables.wave_height"),
        standard_name="sea_surface_wave_significant_height",
        providers={"CMEMS": (("VHM0", _CMEMS),)},
    ),
    _variable(
        "wave_height_max",
        "m",
        "m",
        _SEA,
        message("variable_labels.wave_height_max"),
        message("variables.wave_height_max"),
        standard_name="sea_surface_wave_maximum_height",
        providers={"CMEMS": (("VZMX", _CMEMS),)},
    ),
    _variable(
        "wave_period_peak",
        "s",
        "s",
        _SEA,
        message("variable_labels.wave_period_peak"),
        message("variables.wave_period_peak"),
        standard_name="sea_surface_wave_period_at_variance_spectral_density_maximum",
        providers={"CMEMS": (("VTPK", _CMEMS),)},
    ),
    _variable(
        "wave_period_mean",
        "s",
        "s",
        _SEA,
        message("variable_labels.wave_period_mean"),
        message("variables.wave_period_mean"),
        standard_name=(
            "sea_surface_wave_mean_period_from_variance_spectral_density_second_"
            "frequency_moment"
        ),
        providers={"CMEMS": (("VTM02", _CMEMS),)},
    ),
    _variable(
        "wave_direction",
        "deg",
        "deg",
        _SEA,
        message("variable_labels.wave_direction"),
        message("variables.wave_direction"),
        standard_name="sea_surface_wave_from_direction",
        providers={"CMEMS": (("VMDR", _CMEMS),)},
    ),
)
_BY_ID: Mapping[str, Variable] = MappingProxyType({v.id: v for v in _REGISTRY})


def variables() -> tuple[Variable, ...]:
    """
    Return the registry of variables.

    Returns
    -------
    tuple of Variable
        Every variable, hydrology first, then meteorology, PMAXTP and the series of a
        catchment (ADR-043).
    """
    return _REGISTRY


def get_variable(id_: str, /) -> Variable:
    """
    Return one variable of the registry by its id.

    Parameters
    ----------
    id_ : str
        The id, as the datasets hold it (``H``, ``snow_cover``; case matters:
        ``Q_lstm`` is a discharge, ``q_lstm`` a specific discharge).

    Returns
    -------
    Variable
        The registry's entry.

    Raises
    ------
    ObserwatorValidationError
        If no variable has that id (``details.value``, ``details.allowed``).
    """
    found = _BY_ID.get(id_)
    if found is None:
        raise ObserwatorValidationError(
            message(
                "variables.unknown_variable", variable=id_, known=", ".join(_BY_ID)
            ),
            details={"value": id_, "allowed": list(_BY_ID)},
        )
    return found


def source_codes(provider: str, dataset: str, /) -> Mapping[str, str]:
    """
    The codes of a provider in the files or answers of one dataset, and their variables.

    Parameters
    ----------
    provider : str
        The provider's id (``"CHMU"``).
    dataset : str
        The key of the dataset (``"cz.chmu.meteo_daily"``).

    Returns
    -------
    Mapping of str to str
        Each code (``"SRA"``) and the id of its variable (``"P"``), in the order of
        the registry; empty for a dataset whose files name no variable by a code.
    """
    return MappingProxyType(
        {
            source.code: variable.id
            for variable in _REGISTRY
            for source in variable.providers.get(provider, ())
            if dataset in source.datasets
        }
    )


def list_variables() -> VariablesDocument:
    """
    Return the registry of variables as the document ``obserwator-variables/1``.

    The command ``variables list`` (``GET /api/v1/variables/list``, MCP
    ``obserwator_variables_list``, ADR-043): every variable with its unit as the files
    carry it, its UCUM code, its CF standard name where one fits, the kinds of station
    that measure it, its label and definition, and each provider's own codes of it.

    Returns
    -------
    VariablesDocument
        ``{"schema": "obserwator-variables/1", "variables": [...]}`` in JSON; the
        labels and definitions in the language of the caller (``lang``, English by default).

    Examples
    --------
    >>> document = list_variables()
    >>> [v.unit for v in document.variables if v.id == "Q"]
    ['m3/s']
    """
    return VariablesDocument(_REGISTRY)
