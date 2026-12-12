"""Public parsers for IMGW-PIB, ČHMÚ, Gdańskie Wody, Copernicus Marine, SMHI, Syke, FMI, DMI, SHMÚ, SGU, KNMI, Météo-France and MeteoLux source files, series files and normalized measurements.

Examples
--------
>>> from obserwator import download_hydro_data, parse_zip_file
>>> response = download_hydro_data("dobowe", 2023)
>>> for station, record in parse_zip_file(response.data, "dobowe"):
...     print(f"{station.station_name}: {record.water_level_cm} cm")

>>> from obserwator.parsers import parse_chmu_hydro_daily
>>> name = "H_0-203-1-001000_DQ_2025.json"
>>> for record in parse_chmu_hydro_daily(content, filename=name):
...     print(record.date, record.measurements["Q"].value)
"""

from obserwator._parsing import normalize_archive
from obserwator._parsing.chmu import (
    parse_chmu_groundwater,
    parse_chmu_hydro_daily,
    parse_chmu_meteo_daily,
    parse_chmu_stations,
)
from obserwator._parsing.cmems import parse_cmems_platforms
from obserwator._parsing.common import IMGW_ENCODING
from obserwator._parsing.dmi import parse_dmi_stations
from obserwator._parsing.files import parse_series_export
from obserwator._parsing.fmi import parse_fmi_stations
from obserwator._parsing.gdanskiewody import (
    parse_gdanskiewody_month,
    parse_gdanskiewody_stations,
)
from obserwator._parsing.hydro import (
    parse_daily_csv,
    parse_monthly_csv,
    parse_semi_annual_csv,
    parse_zip_file,
)
from obserwator._parsing.knmi import parse_knmi_stations
from obserwator._parsing.meteo import (
    parse_meteo_climate_daily,
    parse_meteo_precip_daily,
    parse_meteo_synop_daily,
)
from obserwator._parsing.meteofrance import parse_meteofrance_stations
from obserwator._parsing.meteolux import parse_meteolux_stations
from obserwator._parsing.sgu import parse_sgu_stations
from obserwator._parsing.shmu import parse_shmu_stations
from obserwator._parsing.smhi import parse_smhi_stations
from obserwator._parsing.stations import parse_stations_csv
from obserwator._parsing.syke import parse_syke_stations

__all__ = [
    "IMGW_ENCODING",
    "parse_daily_csv",
    "parse_monthly_csv",
    "parse_semi_annual_csv",
    "parse_zip_file",
    "parse_stations_csv",
    "parse_meteo_climate_daily",
    "parse_meteo_precip_daily",
    "parse_meteo_synop_daily",
    "parse_chmu_hydro_daily",
    "parse_chmu_groundwater",
    "parse_chmu_meteo_daily",
    "parse_chmu_stations",
    "parse_gdanskiewody_month",
    "parse_gdanskiewody_stations",
    "parse_cmems_platforms",
    "parse_smhi_stations",
    "parse_syke_stations",
    "parse_fmi_stations",
    "parse_dmi_stations",
    "parse_shmu_stations",
    "parse_sgu_stations",
    "parse_knmi_stations",
    "parse_meteofrance_stations",
    "parse_meteolux_stations",
    "parse_series_export",
    "normalize_archive",
]
