"""
Messages of ``variables.py``: the definition of every variable of the registry (ADR-043).

A definition says what the variable is, whatever dataset holds it; what one dataset's
column is in its source (codes, missing-value markers, periods) stays in its
``variable_notes`` (``obserwator.messages.datasets``).
"""

from obserwator.messages import Text

MESSAGES = {
    # Hydrology
    "water_level": Text(
        "Water level: the height of the water surface above the gauge zero",
        "Stan wody: wysokość zwierciadła wody nad zerem wodowskazu",
    ),
    "discharge": Text(
        "Discharge: the volume of water that flows through a river's cross-section in "
        "a unit of time",
        "Przepływ: objętość wody przepływającej przez przekrój poprzeczny rzeki w "
        "jednostce czasu",
    ),
    "water_temperature": Text(
        "Water temperature of a river, a lake, groundwater or the sea",
        "Temperatura wody rzeki, jeziora, wody podziemnej albo morza",
    ),
    "water_level_min": Text(
        "Lowest water level of the period (a month, a half-year or a year)",
        "Najniższy stan wody okresu (miesiąca, półrocza albo roku)",
    ),
    "water_level_mean": Text(
        "Mean water level of the period (a month, a half-year or a year)",
        "Średni stan wody okresu (miesiąca, półrocza albo roku)",
    ),
    "water_level_max": Text(
        "Highest water level of the period (a month, a half-year or a year)",
        "Najwyższy stan wody okresu (miesiąca, półrocza albo roku)",
    ),
    "discharge_min": Text(
        "Lowest discharge of the period (a month, a half-year or a year)",
        "Najniższy przepływ okresu (miesiąca, półrocza albo roku)",
    ),
    "discharge_mean": Text(
        "Mean discharge of the period (a month, a half-year or a year)",
        "Średni przepływ okresu (miesiąca, półrocza albo roku)",
    ),
    "discharge_max": Text(
        "Highest discharge of the period (a month, a half-year or a year)",
        "Najwyższy przepływ okresu (miesiąca, półrocza albo roku)",
    ),
    "water_temperature_min": Text(
        "Lowest water temperature of the period (a month, a half-year or a year)",
        "Najniższa temperatura wody okresu (miesiąca, półrocza albo roku)",
    ),
    "water_temperature_mean": Text(
        "Mean water temperature of the period (a month, a half-year or a year)",
        "Średnia temperatura wody okresu (miesiąca, półrocza albo roku)",
    ),
    "water_temperature_max": Text(
        "Highest water temperature of the period (a month, a half-year or a year)",
        "Najwyższa temperatura wody okresu (miesiąca, półrocza albo roku)",
    ),
    "water_level_asl": Text(
        "Water level in metres above sea level, of a river, a lake or groundwater, as "
        "the provider publishes it (not every provider names its vertical datum)",
        "Poziom wody w metrach nad poziomem morza, rzeki, jeziora albo wody "
        "podziemnej, jak publikuje go dostawca (nie każdy podaje układ wysokości)",
    ),
    "spring_yield": Text(
        "Yield of a spring: the volume of water it gives in a unit of time",
        "Wydajność źródła: objętość wody, którą daje w jednostce czasu",
    ),
    "depth_to_water": Text(
        "Depth from the ground surface to the groundwater table, positive below the "
        "ground and negative above it (artesian water)",
        "Głębokość od powierzchni terenu do zwierciadła wody podziemnej, dodatnia "
        "poniżej terenu, ujemna nad nim (woda samowypływowa)",
    ),
    # Meteorology
    "air_temperature": Text(
        "Air temperature at the time of the value (a measurement or the value of one "
        "hour)",
        "Temperatura powietrza w czasie wartości (pomiar albo wartość jednej godziny)",
    ),
    "air_temperature_max": Text(
        "Maximum air temperature of the day",
        "Maksymalna temperatura powietrza doby",
    ),
    "air_temperature_min": Text(
        "Minimum air temperature of the day",
        "Minimalna temperatura powietrza doby",
    ),
    "air_temperature_mean": Text(
        "Mean air temperature of the day",
        "Średnia temperatura powietrza doby",
    ),
    "ground_temperature_min": Text(
        "Minimum air temperature at the ground of the day",
        "Minimalna temperatura powietrza przy gruncie w ciągu doby",
    ),
    "precipitation": Text(
        "Precipitation: the depth of the water that fell, snow and ice as their water "
        "equivalent, summed over the period of the value (a day, an hour or ten "
        "minutes)",
        "Opad: wysokość warstwy wody, która spadła (śnieg i lód jako ich równoważnik "
        "wodny), suma za okres wartości (dobę, godzinę albo dziesięć minut)",
    ),
    "precipitation_day": Text(
        "Precipitation sum of the daytime part of the day",
        "Suma opadu pory dziennej doby",
    ),
    "precipitation_night": Text(
        "Precipitation sum of the night",
        "Suma opadu pory nocnej",
    ),
    "precipitation_6h": Text(
        "Precipitation sum of the 6 hours up to the time of the value",
        "Suma opadu z 6 godzin poprzedzających czas wartości",
    ),
    "snow_cover": Text("Depth of the snow cover", "Wysokość pokrywy śnieżnej"),
    "fresh_snow": Text(
        "Depth of the freshly fallen snow", "Wysokość świeżo spadłego śniegu"
    ),
    "snow_water_equivalent": Text(
        "Water equivalent of snow", "Równoważnik wodny śniegu"
    ),
    "sunshine": Text(
        "Sunshine duration: the time the sun shone",
        "Usłonecznienie: czas, przez który świeciło słońce",
    ),
    "rain_duration": Text("Duration of rain", "Czas trwania opadu deszczu"),
    "snowfall_duration": Text("Duration of snowfall", "Czas trwania opadu śniegu"),
    "sleet_duration": Text(
        "Duration of rain with snow", "Czas trwania opadu deszczu ze śniegiem"
    ),
    "hail_duration": Text("Duration of hail", "Czas trwania gradu"),
    "fog_duration": Text("Duration of fog", "Czas trwania mgły"),
    "mist_duration": Text("Duration of mist", "Czas trwania zamglenia"),
    "rime_duration": Text("Duration of rime", "Czas trwania sadzi"),
    "glaze_duration": Text("Duration of glaze", "Czas trwania gołoledzi"),
    "drifting_snow_duration": Text(
        "Duration of low drifting snow", "Czas trwania zamieci śnieżnej niskiej"
    ),
    "blowing_snow_duration": Text(
        "Duration of high drifting (blowing) snow",
        "Czas trwania zamieci śnieżnej wysokiej",
    ),
    "haze_duration": Text("Duration of haze", "Czas trwania zmętnienia"),
    "wind_10_duration": Text(
        "Duration of wind of at least 10 m/s",
        "Czas trwania wiatru o prędkości co najmniej 10 m/s",
    ),
    "wind_15_duration": Text(
        "Duration of wind above 15 m/s",
        "Czas trwania wiatru o prędkości powyżej 15 m/s",
    ),
    "thunderstorm_duration": Text("Duration of thunderstorm", "Czas trwania burzy"),
    "dew_duration": Text("Duration of dew", "Czas trwania rosy"),
    "hoarfrost_duration": Text("Duration of hoarfrost", "Czas trwania szronu"),
    "snow_cover_occurrence": Text(
        "Occurrence of a snow cover on the day: 1 if there was one, else 0",
        "Wystąpienie pokrywy śnieżnej w ciągu doby: 1, gdy wystąpiła, inaczej 0",
    ),
    "lightning_occurrence": Text(
        "Occurrence of lightning on the day: 1 if there was any, else 0",
        "Wystąpienie błyskawicy w ciągu doby: 1, gdy wystąpiła, inaczej 0",
    ),
    "isotherm_lower": Text("Lower isotherm", "Izoterma dolna"),
    "isotherm_upper": Text("Upper isotherm", "Izoterma górna"),
    "actinometry": Text(
        "Actinometry: the sum of the solar radiation of the day",
        "Aktynometria: suma promieniowania słonecznego doby",
    ),
    "cloud_cover": Text("Total cloud cover", "Zachmurzenie ogólne"),
    "wind_speed": Text("Wind speed", "Prędkość wiatru"),
    "wind_direction": Text(
        "Wind direction: where the wind blows from, in degrees clockwise from north",
        "Kierunek wiatru: skąd wieje wiatr, w stopniach od północy zgodnie z ruchem "
        "wskazówek zegara",
    ),
    "wind_variable": Text(
        "Whether the wind had no one direction: 1 if the station reported it as "
        "variable, else 0",
        "Czy wiatr nie miał jednego kierunku: 1, gdy stacja podała wiatr zmienny, "
        "inaczej 0",
    ),
    "wind_height": Text(
        "Height above the surface at which the wind was measured",
        "Wysokość nad powierzchnią, na której zmierzono wiatr",
    ),
    "wind_gust": Text(
        "Wind gust: the highest speed of the wind's short gusts in the period of the "
        "value",
        "Poryw wiatru: największa prędkość krótkich porywów wiatru w okresie wartości",
    ),
    "vapour_pressure": Text(
        "Partial pressure of the water vapour in the air",
        "Ciśnienie cząstkowe pary wodnej w powietrzu",
    ),
    "humidity": Text("Relative humidity of the air", "Wilgotność względna powietrza"),
    "dew_point": Text(
        "Dew point temperature: the temperature to which the air must cool, at its "
        "pressure and water vapour content, to be saturated",
        "Temperatura punktu rosy: temperatura, do której powietrze musi się ochłodzić "
        "przy swoim ciśnieniu i zawartości pary wodnej, aby osiągnąć nasycenie",
    ),
    "pressure_station": Text(
        "Air pressure at the station's level", "Ciśnienie powietrza na poziomie stacji"
    ),
    "pressure_sea": Text(
        "Air pressure reduced to sea level",
        "Ciśnienie powietrza zredukowane do poziomu morza",
    ),
    "air_pressure": Text(
        "Air pressure as the provider publishes it, without its level stated",
        "Ciśnienie powietrza, jak publikuje je dostawca, bez podanego poziomu",
    ),
    "irradiance": Text(
        "Global solar irradiance: the power of the solar radiation reaching a "
        "horizontal surface at the ground",
        "Natężenie promieniowania słonecznego całkowitego: moc promieniowania "
        "docierającego do poziomej powierzchni przy gruncie",
    ),
    # PMAXTP (IMGW-PIB)
    "pmaxtp_ks": Text(
        "Maximum precipitation of a given duration and probability of exceedance (a "
        "quantile of PMAXTP)",
        "Opad maksymalny o danym czasie trwania i prawdopodobieństwie przewyższenia "
        "(kwantyl PMAXTP)",
    ),
    "pmaxtp_sg": Text(
        "Upper bound of the confidence interval of a PMAXTP quantile",
        "Górna granica przedziału ufności kwantyla PMAXTP",
    ),
    "pmaxtp_rb": Text(
        "Estimation error of a PMAXTP quantile", "Błąd estymacji kwantyla PMAXTP"
    ),
    # A catchment's series (CAMELS-PL)
    "precipitation_min": Text(
        "Least precipitation of the day among a catchment's cells",
        "Najmniejszy opad doby wśród komórek zlewni",
    ),
    "precipitation_max": Text(
        "Greatest precipitation of the day among a catchment's cells",
        "Największy opad doby wśród komórek zlewni",
    ),
    "precipitation_sd": Text(
        "Standard deviation of the day's precipitation among a catchment's cells",
        "Odchylenie standardowe opadu doby wśród komórek zlewni",
    ),
    "specific_discharge_lstm": Text(
        "Specific discharge of a catchment simulated by an LSTM model: model output, "
        "no observation",
        "Odpływ jednostkowy zlewni symulowany modelem LSTM: wynik modelu, nie pomiar",
    ),
    "discharge_lstm": Text(
        "Discharge simulated by an LSTM model: model output, no observation",
        "Przepływ symulowany modelem LSTM: wynik modelu, nie pomiar",
    ),
    "specific_discharge_lstm_sd": Text(
        "Standard deviation of the specific discharge of an LSTM model over its "
        "ensemble",
        "Odchylenie standardowe odpływu jednostkowego modelu LSTM w jego zespole",
    ),
    "specific_discharge_hbv": Text(
        "Specific discharge of a catchment simulated by the HBV model: model output, "
        "no observation",
        "Odpływ jednostkowy zlewni symulowany modelem HBV: wynik modelu, nie pomiar",
    ),
    "discharge_hbv": Text(
        "Discharge simulated by the HBV model: model output, no observation",
        "Przepływ symulowany modelem HBV: wynik modelu, nie pomiar",
    ),
    "specific_discharge_hbv_sd": Text(
        "Standard deviation of the specific discharge of the HBV model over its "
        "calibrations",
        "Odchylenie standardowe odpływu jednostkowego modelu HBV między jego "
        "kalibracjami",
    ),
    "pet_hargreaves": Text(
        "Potential evapotranspiration computed by the Hargreaves formula",
        "Ewapotranspiracja potencjalna obliczona wzorem Hargreavesa",
    ),
    "pet_penman": Text(
        "Potential evapotranspiration computed by the Penman–Monteith equation",
        "Ewapotranspiracja potencjalna obliczona równaniem Penmana–Monteitha",
    ),
    # A catchment's hours of ERA5-Land by day (CAMELS-CZ, ADR-073)
    "pet_era5_land": Text(
        "Potential evaporation as ERA5-Land computes it, positive upward (condensation "
        "gives values below zero)",
        "Parowanie potencjalne, jak liczy je ERA5-Land, dodatnie w górę (kondensacja "
        "daje wartości poniżej zera)",
    ),
    "of_the_day": Text("{quantity}: {statistic}", "{quantity}: {statistic}"),
    "day_mean": Text("the mean of the day's hours", "średnia z godzin doby"),
    "day_least": Text("the least hour of the day", "najmniejsza godzina doby"),
    "day_greatest": Text("the greatest hour of the day", "największa godzina doby"),
    "snow_water": Text(
        "Depth of the water the snow cover holds",
        "Warstwa wody zawarta w pokrywie śnieżnej",
    ),
    "net_shortwave": Text(
        "Net solar radiation at the surface, positive downward",
        "Bilans promieniowania słonecznego przy powierzchni, dodatni w dół",
    ),
    "net_longwave": Text(
        "Net thermal radiation at the surface, positive downward",
        "Bilans promieniowania cieplnego przy powierzchni, dodatni w dół",
    ),
    "surface_pressure": Text(
        "Air pressure at the surface of the ground",
        "Ciśnienie powietrza przy powierzchni terenu",
    ),
    "dew_point_2m": Text(
        "Dew point temperature 2 m above the ground",
        "Temperatura punktu rosy 2 m nad gruntem",
    ),
    "wind_east": Text(
        "Eastward component of the wind 10 m above the ground (negative westward)",
        "Składowa wschodnia wiatru 10 m nad gruntem (ujemna ku zachodowi)",
    ),
    "wind_north": Text(
        "Northward component of the wind 10 m above the ground (negative southward)",
        "Składowa północna wiatru 10 m nad gruntem (ujemna ku południu)",
    ),
    "soil_water": Text(
        "Volume of water in a volume of soil {depth} cm below the ground",
        "Objętość wody w objętości gleby {depth} cm pod powierzchnią",
    ),
    # Copernicus Marine's sea (ADR-047).
    "sea_level": Text(
        "Sea level: the height of the sea surface in metres above the platform's own "
        "datum, which differs by country and platform (the catalog names it)",
        "Poziom morza: wysokość powierzchni morza w metrach nad własnym poziomem "
        "odniesienia platformy, różnym w zależności od kraju i platformy (podaje go "
        "katalog)",
    ),
    "salinity": Text(
        "Practical salinity of sea water (PSS-78), dimensionless, written PSU",
        "Zasolenie praktyczne wody morskiej (PSS-78), bezwymiarowe, zapisywane PSU",
    ),
    "current_speed": Text(
        "Speed of the horizontal current of sea water",
        "Prędkość poziomego prądu wody morskiej",
    ),
    "current_direction": Text(
        "Direction of the current: where the water flows to, in degrees clockwise "
        "from north",
        "Kierunek prądu: dokąd płynie woda, w stopniach od północy zgodnie z ruchem "
        "wskazówek zegara",
    ),
    "current_east": Text(
        "Eastward component of the current's velocity (negative westward)",
        "Składowa wschodnia prędkości prądu (ujemna ku zachodowi)",
    ),
    "current_north": Text(
        "Northward component of the current's velocity (negative southward)",
        "Składowa północna prędkości prądu (ujemna ku południu)",
    ),
    "wave_height": Text(
        "Significant wave height Hm0, from the wave spectrum",
        "Wysokość fali znacznej Hm0, z widma falowania",
    ),
    "wave_height_max": Text(
        "Highest single wave of the record (zero crossings)",
        "Najwyższa pojedyncza fala zapisu (przejścia przez zero)",
    ),
    "wave_period_peak": Text(
        "Peak period of the waves: the period of the spectrum's maximum",
        "Okres szczytowy fal: okres maksimum widma",
    ),
    "wave_period_mean": Text(
        "Mean period of the waves Tm02, from the spectrum's moments",
        "Średni okres fal Tm02, z momentów widma",
    ),
    "wave_direction": Text(
        "Mean direction of the waves: where they come from, in degrees clockwise from "
        "north",
        "Średni kierunek fal: skąd nadchodzą, w stopniach od północy zgodnie z ruchem "
        "wskazówek zegara",
    ),
    # Errors
    "unknown_variable": Text(
        "Unknown variable {variable}; the registry's variables: {known}",
        "Nieznana zmienna {variable}; zmienne rejestru: {known}",
    ),
}
