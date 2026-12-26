"""
Messages of ``variables.py``: the name of every variable of the registry (ADR-043).

A name is short, for a heading, a legend or a list, without the unit; each stands under
the key of its definition in ``obserwator.messages.variables``.
"""

from obserwator.messages import Text

MESSAGES = {
    "water_level": Text("water level", "stan wody"),
    "discharge": Text("discharge", "przepływ"),
    "water_temperature": Text("water temperature", "temperatura wody"),
    "water_level_min": Text("lowest water level", "najniższy stan wody"),
    "water_level_mean": Text("mean water level", "średni stan wody"),
    "water_level_max": Text("highest water level", "najwyższy stan wody"),
    "discharge_min": Text("lowest discharge", "najmniejszy przepływ"),
    "discharge_mean": Text("mean discharge", "średni przepływ"),
    "discharge_max": Text("highest discharge", "największy przepływ"),
    "water_temperature_min": Text(
        "lowest water temperature", "najniższa temperatura wody"
    ),
    "water_temperature_mean": Text(
        "mean water temperature", "średnia temperatura wody"
    ),
    "water_temperature_max": Text(
        "highest water temperature", "najwyższa temperatura wody"
    ),
    "water_level_asl": Text(
        "groundwater level above sea level", "rzędna zwierciadła wody"
    ),
    "spring_yield": Text("spring yield", "wydajność źródła"),
    "depth_to_water": Text("depth to water", "głębokość do zwierciadła wody"),
    "air_temperature": Text("air temperature", "temperatura powietrza"),
    "air_temperature_max": Text("maximum temperature", "temperatura maksymalna"),
    "air_temperature_min": Text("minimum temperature", "temperatura minimalna"),
    "air_temperature_mean": Text("mean temperature", "temperatura średnia"),
    "ground_temperature_min": Text("ground temperature", "temperatura przy gruncie"),
    "precipitation": Text("precipitation", "opad"),
    "precipitation_day": Text("precipitation of the day", "opad w dzień"),
    "precipitation_night": Text("precipitation of the night", "opad w nocy"),
    "snow_cover": Text("snow cover", "pokrywa śnieżna"),
    "fresh_snow": Text("fresh snow", "śnieg świeży"),
    "snow_water_equivalent": Text(
        "water equivalent of snow", "równoważnik wodny śniegu"
    ),
    "sunshine": Text("sunshine duration", "usłonecznienie"),
    "rain_duration": Text("duration of rain", "czas trwania deszczu"),
    "snowfall_duration": Text("duration of snowfall", "czas trwania opadu śniegu"),
    "sleet_duration": Text(
        "duration of rain with snow", "czas trwania deszczu ze śniegiem"
    ),
    "hail_duration": Text("duration of hail", "czas trwania gradu"),
    "fog_duration": Text("duration of fog", "czas trwania mgły"),
    "mist_duration": Text("duration of mist", "czas trwania zamglenia"),
    "rime_duration": Text("duration of rime", "czas trwania sadzi"),
    "glaze_duration": Text("duration of glaze", "czas trwania gołoledzi"),
    "drifting_snow_duration": Text(
        "duration of low drifting snow", "czas trwania zamieci niskiej"
    ),
    "blowing_snow_duration": Text(
        "duration of blowing snow", "czas trwania zamieci wysokiej"
    ),
    "haze_duration": Text("duration of haze", "czas trwania zmętnienia"),
    "wind_10_duration": Text(
        "duration of wind ≥ 10 m/s", "czas trwania wiatru ≥ 10 m/s"
    ),
    "wind_15_duration": Text(
        "duration of wind > 15 m/s", "czas trwania wiatru > 15 m/s"
    ),
    "thunderstorm_duration": Text("duration of thunderstorm", "czas trwania burzy"),
    "dew_duration": Text("duration of dew", "czas trwania rosy"),
    "hoarfrost_duration": Text("duration of hoarfrost", "czas trwania szronu"),
    "snow_cover_occurrence": Text(
        "occurrence of a snow cover", "wystąpienie pokrywy śnieżnej"
    ),
    "lightning_occurrence": Text("occurrence of lightning", "wystąpienie błyskawicy"),
    "isotherm_lower": Text("lower isotherm", "izoterma dolna"),
    "isotherm_upper": Text("upper isotherm", "izoterma górna"),
    "actinometry": Text(
        "daily sum of solar radiation", "dobowa suma promieniowania słonecznego"
    ),
    "cloud_cover": Text("cloud cover", "zachmurzenie"),
    "wind_speed": Text("wind speed", "prędkość wiatru"),
    "wind_direction": Text("wind direction", "kierunek wiatru"),
    "wind_gust": Text("wind gust", "poryw wiatru"),
    "vapour_pressure": Text("water vapour pressure", "ciśnienie pary wodnej"),
    "humidity": Text("relative humidity", "wilgotność względna"),
    "dew_point": Text("dew point temperature", "temperatura punktu rosy"),
    "pressure_station": Text("pressure at the station", "ciśnienie na poziomie stacji"),
    "pressure_sea": Text("pressure at sea level", "ciśnienie na poziomie morza"),
    "air_pressure": Text("air pressure", "ciśnienie powietrza"),
    "irradiance": Text("global irradiance", "promieniowanie całkowite"),
    "pmaxtp_ks": Text(
        "maximum precipitation of a given probability (PMAXTP)",
        "opad maksymalny o danym prawdopodobieństwie (PMAXTP)",
    ),
    "pmaxtp_sg": Text(
        "upper confidence bound of the PMAXTP precipitation",
        "górna granica przedziału ufności opadu PMAXTP",
    ),
    "pmaxtp_rb": Text(
        "estimation error of the PMAXTP precipitation", "błąd oszacowania opadu PMAXTP"
    ),
    "precipitation_min": Text(
        "least precipitation in the catchment", "najmniejszy opad w zlewni"
    ),
    "precipitation_max": Text(
        "greatest precipitation in the catchment", "największy opad w zlewni"
    ),
    "precipitation_sd": Text(
        "standard deviation of precipitation", "odchylenie standardowe opadu"
    ),
    "specific_discharge_lstm": Text(
        "specific discharge simulated by LSTM", "odpływ jednostkowy symulowany LSTM"
    ),
    "discharge_lstm": Text("discharge simulated by LSTM", "przepływ symulowany LSTM"),
    "specific_discharge_lstm_sd": Text(
        "standard deviation of the LSTM specific discharge",
        "odchylenie standardowe odpływu jednostkowego LSTM",
    ),
    "specific_discharge_hbv": Text(
        "specific discharge simulated by HBV", "odpływ jednostkowy symulowany HBV"
    ),
    "discharge_hbv": Text("discharge simulated by HBV", "przepływ symulowany HBV"),
    "specific_discharge_hbv_sd": Text(
        "standard deviation of the HBV specific discharge",
        "odchylenie standardowe odpływu jednostkowego HBV",
    ),
    "pet_hargreaves": Text(
        "potential evapotranspiration (Hargreaves)",
        "ewapotranspiracja potencjalna (Hargreaves)",
    ),
    "pet_penman": Text(
        "potential evapotranspiration (Penman-Monteith)",
        "ewapotranspiracja potencjalna (Penman–Monteith)",
    ),
    "sea_level": Text("sea level", "poziom morza"),
    "salinity": Text("salinity", "zasolenie"),
    "current_speed": Text("current speed", "prędkość prądu"),
    "current_direction": Text("current direction", "kierunek prądu"),
    "current_east": Text("eastward current", "składowa wschodnia prądu"),
    "current_north": Text("northward current", "składowa północna prądu"),
    "wave_height": Text("significant wave height", "wysokość fali znacznej"),
    "wave_height_max": Text("highest wave", "fala najwyższa"),
    "wave_period_peak": Text("peak wave period", "okres szczytowy fal"),
    "wave_period_mean": Text("mean wave period", "średni okres fal"),
    "wave_direction": Text("wave direction", "kierunek fal"),
    "precipitation_6h": Text("precipitation of 6 hours", "opad z 6 godzin"),
    "wind_variable": Text("variable wind", "wiatr zmienny"),
    "wind_height": Text("height of the wind measurement", "wysokość pomiaru wiatru"),
    "pet_era5_land": Text(
        "potential evaporation (ERA5-Land)", "ewapotranspiracja potencjalna (ERA5-Land)"
    ),
    "snow_water": Text("water in the snow cover", "zapas wody w pokrywie śnieżnej"),
    "net_shortwave": Text("net solar radiation", "bilans promieniowania słonecznego"),
    "net_longwave": Text("net thermal radiation", "bilans promieniowania cieplnego"),
    "surface_pressure": Text(
        "pressure at the surface", "ciśnienie przy powierzchni terenu"
    ),
    "wind_east": Text("eastward wind", "składowa wschodnia wiatru"),
    "wind_north": Text("northward wind", "składowa północna wiatru"),
    "soil_water": Text("soil water at {depth} cm", "woda w glebie na {depth} cm"),
    "day_least": Text(
        "{quantity}, least hour of the day", "{quantity}, najmniejsza godzina doby"
    ),
    "day_greatest": Text(
        "{quantity}, greatest hour of the day", "{quantity}, największa godzina doby"
    ),
}
