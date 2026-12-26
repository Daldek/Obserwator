"""Words of the store's keys shared by the views: providers, the classes of their sources, countries, station kinds, datasets, variables."""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    "words.provider.imgw": Text(
        "Institute of Meteorology and Water Management – National Research Institute",
        "Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy",
    ),
    "words.provider.chmu": Text(
        "Czech Hydrometeorological Institute", "Czeski Instytut Hydrometeorologiczny"
    ),
    "words.provider.pig": Text(
        "Polish Geological Institute – National Research Institute",
        "Państwowy Instytut Geologiczny – Państwowy Instytut Badawczy",
    ),
    # The classes of the providers' sources (ADR-034 D12), as
    # headings: the operator, not a certificate of quality
    "words.source_class.state": Text("State services", "Służby państwowe"),
    "words.source_class.other": Text("Other sources", "Inne źródła"),
    # The countries of the providers (ISO 3166-1 alpha-2, lower case), as headings
    "words.country.pl": Text("Poland", "Polska"),
    "words.country.cz": Text("Czechia", "Czechy"),
    "words.kind.hydro": Text("hydrological", "hydrologiczna"),
    "words.kind.meteo": Text("meteorological", "meteorologiczna"),
    # Groundwater objects, ČHMÚ's (ADR-032) and PIG-PIB's points (ADR-035): their family,
    # and what an object is (``groundwater_kind`` of the catalog)
    "words.kind.groundwater": Text("hydrogeological", "hydrogeologiczna"),
    "words.groundwater_kind.bore": Text("borehole", "otwór obserwacyjny"),
    "words.groundwater_kind.spring": Text("spring", "źródło"),
    # Copernicus Marine's sea platforms (ADR-047): their family, what a platform is (the
    # In Situ TAC's types of the catalog's ``platform``) and their datasets
    "words.kind.sea": Text("oceanographic", "oceanograficzna"),
    "words.platform_type.tg": Text("tide gauge", "mareograf"),
    "words.platform_type.mo": Text("mooring or buoy", "boja lub stacja kotwiczona"),
    "words.platform_type.ad": Text("ADCP current profiler", "profilomierz prądów ADCP"),
    "words.platform_type.rf": Text("river-flow station", "stacja przepływu rzeki"),
    "words.dataset.eu_cmems_tide_gauge_hourly.title": Text(
        "Hourly sea level and water temperature of the tide gauges (Copernicus Marine)",
        "Godzinowy poziom morza i temperatura wody mareografów (Copernicus Marine)",
    ),
    "words.dataset.eu_cmems_tide_gauge_hourly.short": Text("Tide gauges", "Mareografy"),
    "words.dataset.eu_cmems_tide_gauge_hourly.note": Text(
        "Sea level in metres above the platform's own datum (its catalog's sea-level "
        "datum), never comparable across datums. Each value is the record nearest "
        "the full hour (within 30 minutes), only with the QC flag 1 or 2 (good or "
        "probably good): Copernicus Marine's near-real-time data under automatic "
        "checks.",
        "Poziom morza w metrach nad własnym poziomem odniesienia platformy (podanym "
        "w jej katalogu), nieporównywalny między poziomami odniesienia. Każda "
        "wartość to zapis najbliższy pełnej godziny (do 30 minut), tylko z flagą QC "
        "1 albo 2 (dobra albo prawdopodobnie dobra): dane Copernicus Marine w czasie "
        "zbliżonym do rzeczywistego, po kontroli automatycznej.",
    ),
    "words.dataset.eu_cmems_mooring_hourly.title": Text(
        "Hourly values of the moorings and buoys at one level (Copernicus Marine)",
        "Godzinowe wartości stacji kotwiczonych i boi z jednego poziomu "
        "(Copernicus Marine)",
    ),
    "words.dataset.eu_cmems_mooring_hourly.short": Text(
        "Moorings", "Stacje kotwiczone"
    ),
    "words.dataset.eu_cmems_mooring_hourly.note": Text(
        "A parameter the platform measured at one level in the month (sea level, "
        "temperature, salinity, currents, waves). Each value is the record nearest "
        "the full hour (within 30 minutes), only with the QC flag 1 or 2. Measured at "
        "two or more depths, a parameter is a profile, listed in “Station "
        "information”.",
        "Parametr mierzony przez platformę w miesiącu na jednym poziomie (poziom "
        "morza, temperatura, zasolenie, prądy, falowanie). Każda wartość to zapis "
        "najbliższy pełnej godziny (do 30 minut), tylko z flagą QC 1 albo 2. "
        "Mierzony na dwóch lub więcej głębokościach parametr jest profilem, "
        "wymienionym w „Informacjach o stacji”.",
    ),
    "words.dataset.eu_cmems_wind_hourly.title": Text(
        "Hourly wind of the platforms (Copernicus Marine)",
        "Godzinowy wiatr platform (Copernicus Marine)",
    ),
    "words.dataset.eu_cmems_wind_hourly.short": Text("Wind", "Wiatr"),
    "words.dataset.eu_cmems_wind_hourly.note": Text(
        "The wind at the platform's own height, given beside it in metres above the "
        "sea, not at 10 metres. Each value is the record nearest the full hour (within "
        "30 minutes), only with the QC flag 1 or 2.",
        "Wiatr na wysokości własnej platformy, podanej obok w metrach nad morzem, a nie "
        "na 10 metrach. Każda wartość to zapis najbliższy pełnej godziny (do 30 minut), "
        "tylko z flagą QC 1 albo 2.",
    ),
    "words.dataset.eu_cmems_mooring_profiles.title": Text(
        "Hourly profiles of the moorings and buoys (Copernicus Marine)",
        "Godzinowe profile stacji kotwiczonych i boi (Copernicus Marine)",
    ),
    "words.dataset.eu_cmems_mooring_profiles.short": Text(
        "Mooring profiles", "Profile stacji kotwiczonych"
    ),
    "words.dataset.eu_cmems_adcp_profiles.title": Text(
        "Hourly current profiles of the ADCPs (Copernicus Marine)",
        "Godzinowe profile prądów profilomierzy ADCP (Copernicus Marine)",
    ),
    "words.dataset.eu_cmems_adcp_profiles.short": Text("ADCP profiles", "Profile ADCP"),
    "words.dataset.pl_imgw_hydro_daily.title": Text(
        "Daily hydrological data (IMGW-PIB)", "Dane hydrologiczne dobowe (IMGW-PIB)"
    ),
    "words.dataset.pl_imgw_hydro_daily.short": Text("Daily", "Dobowe"),
    "words.dataset.pl_imgw_hydro_monthly.title": Text(
        "Monthly hydrological data (IMGW-PIB)",
        "Dane hydrologiczne miesięczne (IMGW-PIB)",
    ),
    "words.dataset.pl_imgw_hydro_monthly.short": Text("Monthly", "Miesięczne"),
    "words.dataset.pl_imgw_hydro_semiannual.title": Text(
        "Half-year characteristics (IMGW-PIB)", "Charakterystyki półroczne (IMGW-PIB)"
    ),
    "words.dataset.pl_imgw_hydro_semiannual.short": Text("Half-yearly", "Półroczne"),
    "words.dataset.pl_imgw_meteo_climate_daily.title": Text(
        "Daily climate data (IMGW-PIB)", "Dane klimatyczne dobowe (IMGW-PIB)"
    ),
    "words.dataset.pl_imgw_meteo_climate_daily.short": Text("Climate", "Klimatyczne"),
    "words.dataset.pl_imgw_meteo_precip_daily.title": Text(
        "Daily precipitation data (IMGW-PIB)", "Dane opadowe dobowe (IMGW-PIB)"
    ),
    "words.dataset.pl_imgw_meteo_precip_daily.short": Text("Precipitation", "Opadowe"),
    "words.dataset.pl_imgw_meteo_synop_daily.title": Text(
        "Daily synoptic data (IMGW-PIB)", "Dane synoptyczne dobowe (IMGW-PIB)"
    ),
    "words.dataset.pl_imgw_meteo_synop_daily.short": Text("Synoptic", "Synoptyczne"),
    # The hourly series built from the tiers (ADR-031)
    "words.dataset.pl_imgw_hydro_subdaily.title": Text(
        "Hourly hydrological data (IMGW-PIB)", "Dane hydrologiczne godzinowe (IMGW-PIB)"
    ),
    "words.dataset.pl_imgw_hydro_subdaily.short": Text("Hourly", "Godzinowe"),
    "words.dataset.pl_imgw_meteo_subdaily.title": Text(
        "Hourly synoptic data (IMGW-PIB)", "Dane synoptyczne godzinowe (IMGW-PIB)"
    ),
    "words.dataset.pl_imgw_meteo_subdaily.short": Text("Hourly", "Godzinowe"),
    "words.dataset.cz_chmu_hydro_daily.title": Text(
        "Daily hydrological data (ČHMÚ)", "Dane hydrologiczne dobowe (ČHMÚ)"
    ),
    "words.dataset.cz_chmu_hydro_daily.short": Text("Daily", "Dobowe"),
    "words.dataset.cz_chmu_meteo_daily.title": Text(
        "Daily meteorological data (ČHMÚ)", "Dane meteorologiczne dobowe (ČHMÚ)"
    ),
    "words.dataset.cz_chmu_meteo_daily.short": Text("Daily", "Dobowe"),
    "words.dataset.cz_chmu_groundwater_daily.title": Text(
        "Daily groundwater data (ČHMÚ)", "Dane dobowe wód podziemnych (ČHMÚ)"
    ),
    "words.dataset.cz_chmu_groundwater_daily.short": Text("Daily", "Dobowe"),
    "words.dataset.cz_chmu_groundwater_weekly.title": Text(
        "Weekly groundwater data (ČHMÚ)", "Dane tygodniowe wód podziemnych (ČHMÚ)"
    ),
    "words.dataset.cz_chmu_groundwater_weekly.short": Text("Weekly", "Tygodniowe"),
    # A dataset's note, under its series in „Dane pomiarowo-obserwacyjne”
    "words.dataset.cz_chmu_groundwater_weekly.note": Text(
        "ČHMÚ takes its weekly readings mostly on Wednesdays.",
        "ČHMÚ wykonuje odczyty tygodniowe zwykle w środy.",
    ),
    "words.dataset.cz_chmu_hydro_subdaily.title": Text(
        "Hourly hydrological data (ČHMÚ)", "Dane hydrologiczne godzinowe (ČHMÚ)"
    ),
    "words.dataset.cz_chmu_hydro_subdaily.short": Text("Hourly", "Godzinowe"),
    # PIG-PIB's readings and the hours of its automatic points (ADR-035)
    "words.dataset.pl_pig_groundwater_readings.title": Text(
        "Groundwater readings (PIG-PIB)", "Odczyty wód podziemnych (PIG-PIB)"
    ),
    "words.dataset.pl_pig_groundwater_readings.short": Text("Readings", "Odczyty"),
    "words.dataset.pl_pig_groundwater_readings.note": Text(
        "PIG-PIB's readings of its groundwater monitoring (MWP), each at its own date: "
        "the measurement of 06:00 UTC, daily where it is automatic and every Monday "
        "where it is manual. depth_to_water is the depth of the water table below the "
        "ground as published (m below ground): negative where the water stands above "
        "the ground. H_asl = ground elevation − depth_to_water, in metres above sea "
        "level, from the ground elevation of the station catalog: as accurate as that "
        "elevation (to the centimetre, the decimetre or the metre by point), and "
        "PIG-PIB names no vertical datum. spring_yield is the yield of a spring.",
        "Odczyty z Monitoringu Wód Podziemnych (MWP) PIG-PIB, każdy w dniu pomiaru: "
        "pomiar z godz. 6:00 UTC, codzienny tam, gdzie jest automatyczny, i w każdy "
        "poniedziałek tam, gdzie jest ręczny. depth_to_water to głębokość zwierciadła "
        "wody pod powierzchnią terenu, jak publikuje ją PIG-PIB (m p.p.t.): ujemna, gdy "
        "woda stoi nad powierzchnią terenu. H_asl = rzędna terenu − depth_to_water, w m "
        "n.p.m., z rzędną terenu z katalogu stacji: dokładna jak ta rzędna (do "
        "centymetra, decymetra albo metra, zależnie od punktu), a PIG-PIB nie podaje "
        "układu wysokości. spring_yield to wydajność źródła.",
    ),
    "words.dataset.pl_pig_groundwater_subdaily.title": Text(
        "Hourly groundwater data (PIG-PIB)", "Dane godzinowe wód podziemnych (PIG-PIB)"
    ),
    "words.dataset.pl_pig_groundwater_subdaily.short": Text("Hourly", "Godzinowe"),
    "words.dataset.pl_pig_groundwater_subdaily.note": Text(
        "The hourly measurements of PIG-PIB's automatic points as published without "
        "validation (mwp_auto), harvested every night: each value at a full hour, UTC "
        "(the logger's time cut to the hour); depth_to_water and H_asl as in the "
        "readings. They are never joined to the readings: a point's reading is its "
        "value of 06:00 UTC, checked and rounded to the centimetre.",
        "Pomiary godzinowe punktów automatycznych PIG-PIB, publikowane bez walidacji "
        "(mwp_auto) i pobierane co noc: każda wartość o pełnej godzinie UTC (czas "
        "rejestratora obcięty do godziny); depth_to_water i H_asl jak w odczytach. Nie "
        "są łączone z odczytami: odczyt punktu to jego wartość z godz. 6:00 UTC, "
        "sprawdzona i zaokrąglona do centymetra.",
    ),
    # The hourly water temperature of PIG-PIB's loggers (ADR-041 and its erratum of
    # 2026-12-06): „Dane” offers it at a point that has it, the card mentions it.
    "words.dataset.pl_pig_groundwater_logger_subdaily.title": Text(
        "Hourly water temperature (PIG-PIB)", "Godzinowa temperatura wody (PIG-PIB)"
    ),
    "words.dataset.pl_pig_groundwater_logger_subdaily.short": Text(
        "Temperature", "Temperatura"
    ),
    "words.dataset.pl_pig_groundwater_logger_subdaily.note": Text(
        "Water temperature measured by the logger's sensor, without validation; where "
        "the logger is not under water, the temperature of the air in the bore. Each "
        "value at a full hour, UTC (the logger's time cut to the hour), as PIG-PIB "
        "publishes it (mwp_auto), harvested every night.",
        "Temperatura wody mierzona czujnikiem rejestratora, bez walidacji; gdy "
        "rejestrator nie jest zanurzony, to temperatura powietrza w otworze. Każda "
        "wartość o pełnej godzinie UTC (czas rejestratora obcięty do godziny), jak "
        "publikuje ją PIG-PIB (mwp_auto), pobierana co noc.",
    ),
    "words.dataset.pl_pig_groundwater_logger_subdaily.card": Text(
        "The point's logger also measures the water temperature every hour: its series "
        "is in “Measurement and observation data”, dataset “Temperature”, as "
        "operational data, unverified. Where the logger is not under water, it "
        "measures the temperature of the air in the bore.",
        "Rejestrator punktu mierzy też co godzinę temperaturę wody: jej szereg jest w "
        "sekcji „Dane pomiarowo-obserwacyjne”, zbiór „Temperatura”, jako dane "
        "operacyjne, niezweryfikowane. Gdy rejestrator nie jest zanurzony, mierzy "
        "temperaturę powietrza w otworze.",
    ),
    # CAMELS-PL's catchment series of IMGW-PIB's gauges (ADR-036): the E-OBS and G2DC-PL+
    # forcings and the simulations, a model's output
    "words.dataset.pl_camels_forcing_eobs_daily.title": Text(
        "Daily catchment meteorology from E-OBS (CAMELS-PL)",
        "Dobowa meteorologia zlewni z E-OBS (CAMELS-PL)",
    ),
    "words.dataset.pl_camels_forcing_eobs_daily.short": Text(
        "E-OBS meteorology", "Meteorologia E-OBS"
    ),
    "words.dataset.pl_camels_forcing_eobs_daily.note": Text(
        "CAMELS-PL's daily means of E-OBS over the gauge's catchment, as published: "
        "precipitation P with its minimum, maximum and standard deviation over the "
        "catchment's cells, temperatures, wind speed, relative humidity, global "
        "irradiance and pressure at sea level. Gridded values, not measurements at "
        "the gauge; under the E-OBS data policy.",
        "Dobowe średnie E-OBS dla zlewni wodowskazu z CAMELS-PL, jak je opublikowano: "
        "opad P z minimum, maksimum i odchyleniem standardowym po komórkach zlewni, "
        "temperatury, prędkość wiatru, wilgotność względna, promieniowanie całkowite i "
        "ciśnienie na poziomie morza. Wartości z siatki, nie pomiary na wodowskazie; "
        "na zasadach E-OBS.",
    ),
    "words.dataset.pl_camels_forcing_g2dc_daily.title": Text(
        "Daily catchment meteorology from G2DC-PL+ (CAMELS-PL)",
        "Dobowa meteorologia zlewni z G2DC-PL+ (CAMELS-PL)",
    ),
    "words.dataset.pl_camels_forcing_g2dc_daily.short": Text(
        "G2DC-PL+ meteorology", "Meteorologia G2DC-PL+"
    ),
    "words.dataset.pl_camels_forcing_g2dc_daily.note": Text(
        "CAMELS-PL's daily means of G2DC-PL+ over the gauge's catchment, as published: "
        "precipitation P with its minimum, maximum and standard deviation over the "
        "catchment's cells, temperatures, wind speed and relative humidity. Gridded "
        "values, not measurements at the gauge.",
        "Dobowe średnie G2DC-PL+ dla zlewni wodowskazu z CAMELS-PL, jak je opublikowano: "
        "opad P z minimum, maksimum i odchyleniem standardowym po komórkach zlewni, "
        "temperatury, prędkość wiatru i wilgotność względna. Wartości z siatki, nie "
        "pomiary na wodowskazie.",
    ),
    "words.dataset.pl_camels_simulations_daily.title": Text(
        "Simulated daily discharge (CAMELS-PL)",
        "Symulowany przepływ dobowy (CAMELS-PL)",
    ),
    "words.dataset.pl_camels_simulations_daily.short": Text(
        "Simulations (CAMELS-PL)", "Symulacje (CAMELS-PL)"
    ),
    "words.dataset.pl_camels_simulations_daily.note": Text(
        "A model's output, not observations: CAMELS-PL's discharge simulated by an LSTM "
        "network and the HBV model (the ensemble's median and its standard deviation; "
        "q as specific discharge in mm a day, Q in m³/s; LSTM values below zero kept as "
        "published) and potential evapotranspiration by Hargreaves and by "
        "Penman-Monteith. For the measured discharge see IMGW-PIB's daily data.",
        "Wynik modelu, nie obserwacje: przepływ z CAMELS-PL symulowany siecią LSTM i "
        "modelem HBV (mediana zespołu i jej odchylenie standardowe; q jako odpływ "
        "jednostkowy w mm na dobę, Q w m³/s; ujemne wartości LSTM zostawione, jak je "
        "opublikowano) oraz ewapotranspiracja potencjalna według Hargreavesa i "
        "Penmana-Monteitha. Zmierzony przepływ podają dane dobowe IMGW-PIB.",
    ),
    # CAMELS-CZ's catchment series of ČHMÚ's gauges (ADR-073)
    "words.dataset.cz_camelschmu_forcing_era5land_daily.title": Text(
        "Daily catchment meteorology from ERA5-Land (CAMELS-CZ)",
        "Dobowa meteorologia zlewni z ERA5-Land (CAMELS-CZ)",
    ),
    "words.dataset.cz_camelschmu_forcing_era5land_daily.short": Text(
        "ERA5-Land meteorology", "Meteorologia ERA5-Land"
    ),
    "words.dataset.cz_camelschmu_forcing_era5land_daily.note": Text(
        "CAMELS-CZ's daily means of ERA5-Land over the gauge's catchment, as "
        "published: precipitation, temperatures, dew point, wind, pressure, radiation, "
        "snow, soil water and potential evapotranspiration; min and max are the least "
        "and the greatest hour of the day. Values of a reanalysis, not measurements at "
        "the gauge; for non-commercial use.",
        "Dobowe średnie ERA5-Land dla zlewni wodowskazu z CAMELS-CZ, jak je "
        "opublikowano: opad, temperatury, punkt rosy, wiatr, ciśnienie, "
        "promieniowanie, śnieg, woda w glebie i ewapotranspiracja potencjalna; min i "
        "max to najmniejsza i największa godzina doby. Wartości reanalizy, nie pomiary "
        "na wodowskazie; do użytku niekomercyjnego.",
    ),
    "words.dataset.cz_camelschmu_forcing_chmu_daily.title": Text(
        "Daily catchment meteorology from ČHMÚ (CAMELS-CZ)",
        "Dobowa meteorologia zlewni z ČHMÚ (CAMELS-CZ)",
    ),
    "words.dataset.cz_camelschmu_forcing_chmu_daily.short": Text(
        "Catchment meteorology", "Meteorologia zlewni"
    ),
    "words.dataset.cz_camelschmu_forcing_chmu_daily.note": Text(
        "CAMELS-CZ's daily means of ČHMÚ's precipitation and temperature over the "
        "gauge's catchment, as published, with potential evapotranspiration by "
        "Penman-Monteith. Means over the catchment, not measurements at the gauge; for "
        "non-commercial use.",
        "Dobowe średnie opadu i temperatury ČHMÚ dla zlewni wodowskazu z CAMELS-CZ, "
        "jak je opublikowano, z ewapotranspiracją potencjalną według "
        "Penmana-Monteitha. Średnie ze zlewni, nie pomiary na wodowskazie; do użytku "
        "niekomercyjnego.",
    ),
    "words.variable.h": Text("water level", "stan wody"),
    "words.variable.q": Text("discharge", "przepływ"),
    "words.variable.t": Text("water temperature", "temperatura wody"),
    "words.variable.h_asl": Text(
        "groundwater level above sea level", "rzędna zwierciadła wody"
    ),
    "words.variable.depth_to_water": Text(
        "depth to water", "głębokość do zwierciadła wody"
    ),
    "words.variable.spring_yield": Text("spring yield", "wydajność źródła"),
    # CAMELS-PL's series (ADR-036): a specific discharge (q_lstm, mm a day) has the key
    # specific_<name>, apart from the discharge (Q_lstm, m³/s), in lower case the same
    "words.variable.p_sd": Text(
        "standard deviation of precipitation", "odchylenie standardowe opadu"
    ),
    "words.variable.irradiance": Text("global irradiance", "promieniowanie całkowite"),
    "words.variable.q_lstm": Text(
        "discharge simulated by LSTM", "przepływ symulowany LSTM"
    ),
    "words.variable.specific_q_lstm": Text(
        "specific discharge simulated by LSTM", "odpływ jednostkowy symulowany LSTM"
    ),
    "words.variable.specific_q_lstm_sd": Text(
        "standard deviation of the LSTM specific discharge",
        "odchylenie standardowe odpływu jednostkowego LSTM",
    ),
    "words.variable.q_hbv": Text(
        "discharge simulated by HBV", "przepływ symulowany HBV"
    ),
    "words.variable.specific_q_hbv": Text(
        "specific discharge simulated by HBV", "odpływ jednostkowy symulowany HBV"
    ),
    "words.variable.specific_q_hbv_sd": Text(
        "standard deviation of the HBV specific discharge",
        "odchylenie standardowe odpływu jednostkowego HBV",
    ),
    "words.variable.pet_hargreaves": Text(
        "potential evapotranspiration (Hargreaves)",
        "ewapotranspiracja potencjalna (Hargreaves)",
    ),
    "words.variable.pet_penman": Text(
        "potential evapotranspiration (Penman-Monteith)",
        "ewapotranspiracja potencjalna (Penman-Monteith)",
    ),
    # CAMELS-CZ's ERA5-Land (ADR-073); `_min` and `_max` are the hour's of the day
    "words.variable.pet_era5_land": Text(
        "potential evaporation (ERA5-Land)", "parowanie potencjalne (ERA5-Land)"
    ),
    "words.variable.swe": Text("water in the snow cover", "woda w pokrywie śnieżnej"),
    "words.variable.net_shortwave": Text(
        "net solar radiation", "bilans promieniowania słonecznego"
    ),
    "words.variable.net_longwave": Text(
        "net thermal radiation", "bilans promieniowania cieplnego"
    ),
    "words.variable.surface_pressure": Text(
        "pressure at the surface", "ciśnienie przy powierzchni terenu"
    ),
    "words.variable.dew_point": Text(
        "dew point temperature", "temperatura punktu rosy"
    ),
    "words.variable.wind_east": Text("eastward wind", "składowa wschodnia wiatru"),
    "words.variable.wind_north": Text("northward wind", "składowa północna wiatru"),
    "words.variable.soil_water_1": Text(
        "soil water at 0–7 cm", "woda w glebie na 0–7 cm"
    ),
    "words.variable.soil_water_2": Text(
        "soil water at 7–28 cm", "woda w glebie na 7–28 cm"
    ),
    "words.variable.soil_water_3": Text(
        "soil water at 28–100 cm", "woda w glebie na 28–100 cm"
    ),
    "words.variable.soil_water_4": Text(
        "soil water at 100–289 cm", "woda w glebie na 100–289 cm"
    ),
    "words.variable.tmax": Text("maximum temperature", "temperatura maksymalna"),
    "words.variable.tmin": Text("minimum temperature", "temperatura minimalna"),
    "words.variable.tmean": Text("mean temperature", "temperatura średnia"),
    "words.variable.tground": Text("ground temperature", "temperatura przy gruncie"),
    "words.variable.p": Text("precipitation", "opad"),
    "words.variable.snow_cover": Text("snow cover", "pokrywa śnieżna"),
    "words.variable.fresh_snow": Text("fresh snow", "śnieg świeży"),
    "words.variable.snow_water_equivalent": Text(
        "water equivalent of snow", "równoważnik wodny śniegu"
    ),
    "words.variable.sunshine": Text("sunshine duration", "usłonecznienie"),
    "words.variable.rain_duration": Text("duration of rain", "czas trwania deszczu"),
    "words.variable.snowfall_duration": Text(
        "duration of snowfall", "czas trwania opadu śniegu"
    ),
    "words.variable.sleet_duration": Text(
        "duration of rain with snow", "czas trwania deszczu ze śniegiem"
    ),
    "words.variable.hail_duration": Text("duration of hail", "czas trwania gradu"),
    "words.variable.fog_duration": Text("duration of fog", "czas trwania mgły"),
    "words.variable.mist_duration": Text("duration of mist", "czas trwania zamglenia"),
    "words.variable.rime_duration": Text("duration of rime", "czas trwania sadzi"),
    "words.variable.glaze_duration": Text(
        "duration of glaze", "czas trwania gołoledzi"
    ),
    "words.variable.drifting_snow_duration": Text(
        "duration of low drifting snow", "czas trwania zamieci niskiej"
    ),
    "words.variable.blowing_snow_duration": Text(
        "duration of blowing snow", "czas trwania zamieci wysokiej"
    ),
    "words.variable.haze_duration": Text("duration of haze", "czas trwania zmętnienia"),
    "words.variable.wind_10_duration": Text(
        "duration of wind ≥ 10 m/s", "czas trwania wiatru ≥ 10 m/s"
    ),
    "words.variable.wind_15_duration": Text(
        "duration of wind > 15 m/s", "czas trwania wiatru > 15 m/s"
    ),
    "words.variable.thunderstorm_duration": Text(
        "duration of thunderstorm", "czas trwania burzy"
    ),
    "words.variable.dew_duration": Text("duration of dew", "czas trwania rosy"),
    "words.variable.hoarfrost_duration": Text(
        "duration of hoarfrost", "czas trwania szronu"
    ),
    "words.variable.snow_cover_occurrence": Text(
        "snow cover (0/1)", "pokrywa śnieżna (0/1)"
    ),
    "words.variable.lightning_occurrence": Text("lightning (0/1)", "błyskawica (0/1)"),
    "words.variable.isotherm_lower": Text("lower isotherm", "izoterma dolna"),
    "words.variable.isotherm_upper": Text("upper isotherm", "izoterma górna"),
    "words.variable.actinometry": Text("actinometry", "aktynometria"),
    "words.variable.cloud_cover": Text("cloud cover", "zachmurzenie"),
    "words.variable.wind_speed": Text("wind speed", "prędkość wiatru"),
    "words.variable.wind_direction": Text("wind direction", "kierunek wiatru"),
    "words.variable.wind_variable": Text("variable wind (0/1)", "wiatr zmienny (0/1)"),
    "words.variable.wind_height": Text(
        "height of the wind measurement", "wysokość pomiaru wiatru"
    ),
    "words.variable.wind_gust": Text("wind gust", "poryw wiatru"),
    "words.variable.tair": Text("air temperature", "temperatura powietrza"),
    "words.variable.p_6h": Text("precipitation of 6 hours", "opad z 6 godzin"),
    "words.variable.vapour_pressure": Text(
        "water vapour pressure", "ciśnienie pary wodnej"
    ),
    "words.variable.humidity": Text("relative humidity", "wilgotność względna"),
    "words.variable.pressure_station": Text(
        "pressure at the station", "ciśnienie na poziomie stacji"
    ),
    "words.variable.pressure_sea": Text(
        "pressure at sea level", "ciśnienie na poziomie morza"
    ),
    "words.variable.p_day": Text("precipitation of the day", "opad w dzień"),
    "words.variable.p_night": Text("precipitation of the night", "opad w nocy"),
    # Copernicus Marine's sea (ADR-047)
    "words.variable.sea_level": Text("sea level", "poziom morza"),
    "words.variable.salinity": Text("salinity", "zasolenie"),
    "words.variable.current_speed": Text("current speed", "prędkość prądu"),
    "words.variable.current_direction": Text("current direction", "kierunek prądu"),
    "words.variable.current_east": Text("eastward current", "składowa wschodnia prądu"),
    "words.variable.current_north": Text(
        "northward current", "składowa północna prądu"
    ),
    "words.variable.wave_height": Text(
        "significant wave height", "wysokość fali znacznej"
    ),
    "words.variable.wave_height_max": Text("highest wave", "fala najwyższa"),
    "words.variable.wave_period_peak": Text("peak wave period", "okres szczytowy fal"),
    "words.variable.wave_period_mean": Text("mean wave period", "średni okres fal"),
    "words.variable.wave_direction": Text("wave direction", "kierunek fal"),
    "words.flag.value": Text("value", "wartość"),
    "words.flag.missing": Text("missing", "brak"),
    "words.flag.no_phenomenon": Text("no phenomenon", "brak zjawiska"),
    "words.flag.accumulated": Text("sum of several days", "suma z kilku dni"),
    "words.flag.provider_error": Text("provider's error", "błąd dostawcy"),
    "words.period.winter": Text("winter (XI–IV)", "zima (XI–IV)"),
    "words.period.summer": Text("summer (V–X)", "lato (V–X)"),
    "words.period.annual": Text("year", "rok"),
}
