"""Messages of the stored analyses (``store/analyses.py``, ``store/analysis_registry.py``, ``_programs.py``)."""

from obserwator.messages import Text

MESSAGES = {
    # --- the programs --------------------------------------------------------------------
    "program_not_installed": Text(
        "The program of {program} was not found: {tool} is not on PATH",
        "Nie znaleziono programu {program}: polecenia {tool} nie ma na ścieżce PATH",
    ),
    "program_not_found": Text(
        "The program of {program} that the setting {variable} names was not found",
        "Nie znaleziono programu {program}, który podaje ustawienie {variable}",
    ),
    "hint_program": Text(
        "Install the newest release of {program} "
        "(https://github.com/Daldek/{program}/releases): "
        "uv tool install '{tool} @ git+https://github.com/Daldek/{program}@v<version>'. "
        "Where {tool} is not on PATH, set {variable} ([obserwator] {setting}) to the "
        "full path of its program",
        "Zainstaluj najnowsze wydanie programu {program} "
        "(https://github.com/Daldek/{program}/releases): "
        "uv tool install '{tool} @ git+https://github.com/Daldek/{program}@v<wersja>'. "
        "Gdy polecenia {tool} nie ma na ścieżce PATH, podaj w {variable} "
        "([obserwator] {setting}) pełną ścieżkę programu",
    ),
    "program_unsupported": Text(
        "{program} {version} cannot compute the analyses of this Obserwator: it lacks "
        "these commands or computes them by an earlier rule: {commands}",
        "{program} {version} nie policzy analiz tego Obserwatora: nie ma tych poleceń "
        "albo liczy je według wcześniejszej reguły: {commands}",
    ),
    "program_command_invalid": Text(
        "{variable} is no command line: {reason}",
        "{variable} nie jest wierszem poleceń: {reason}",
    ),
    "program_failed": Text(
        "The program of {program} ended with the exit code {code}: {reason}",
        "Program {program} zakończył się kodem {code}: {reason}",
    ),
    "program_unreadable": Text(
        "The program of {program} gave an answer that is not its document: {reason}",
        "Program {program} dał odpowiedź, która nie jest jego dokumentem: {reason}",
    ),
    "program_line_count": Text(
        "The program of {program} wrote {lines} lines for {calls} calls",
        "Program {program} zapisał {lines} wierszy dla {calls} wywołań",
    ),
    "program_version_changed": Text(
        "The version of {program} changed during the computation: {before} → {after}",
        "Wersja programu {program} zmieniła się w trakcie obliczeń: {before} → {after}",
    ),
    "program_timeout": Text(
        "{program} did not finish within {seconds} s",
        "{program} nie skończył obliczeń w ciągu {seconds} s",
    ),
    "program_skipped": Text(
        "The analyses computed by {program} were left as they are: {reason}. {hint}",
        "Analizy liczone programem {program} pozostawiono bez zmian: {reason}. {hint}",
    ),
    # --- the registry ---------------------------------------------------------------------
    "unknown_analysis": Text(
        "Unknown analysis {analysis}",
        "Nieznana analiza {analysis}",
    ),
    "hint_analysis_definitions": Text(
        "The ids of the analyses: analysis_definitions() or obserwator analyses list",
        "Identyfikatory analiz: analysis_definitions() albo obserwator analyses list",
    ),
    "unknown_kind": Text(
        "Unknown kind of station {kind}; allowed: hydro, meteo, sea",
        "Nieznany rodzaj stacji {kind}; dozwolone: hydro, meteo, sea",
    ),
    "option_value_invalid": Text(
        "Invalid value {value} of the option {option}: {reason}",
        "Niepoprawna wartość {value} opcji {option}: {reason}",
    ),
    "option_not_overridable": Text(
        "The option {option} of the analysis {analysis} cannot be changed; allowed: {allowed}",
        "Opcji {option} analizy {analysis} nie można zmienić; dozwolone: {allowed}",
    ),
    "options_not_mapping": Text(
        "The options must be a mapping of option names to values",
        "Opcje muszą być słownikiem nazw opcji i wartości",
    ),
    "option_pair_invalid": Text(
        "An option of the analysis is written name=value, pairs separated by "
        "semicolons: {pair}",
        "Opcję analizy zapisuje się nazwa=wartość, pary oddziela średnik: {pair}",
    ),
    "option_twice": Text(
        "The option {option} of the analysis is given twice",
        "Opcja {option} analizy jest podana dwa razy",
    ),
    "reason_integer": Text("an integer is expected", "oczekiwano liczby całkowitej"),
    "reason_number": Text("a number is expected", "oczekiwano liczby"),
    "reason_boolean": Text("true or false is expected", "oczekiwano true albo false"),
    "reason_enum": Text("allowed: {allowed}", "dozwolone: {allowed}"),
    "reason_array": Text("a list of numbers is expected", "oczekiwano listy liczb"),
    "reason_items": Text(
        "from {minimum} to {maximum} items are expected",
        "oczekiwano od {minimum} do {maximum} elementów",
    ),
    "reason_minimum": Text("at least {limit}", "co najmniej {limit}"),
    "reason_maximum": Text("at most {limit}", "co najwyżej {limit}"),
    "reason_exclusive_minimum": Text("more than {limit}", "więcej niż {limit}"),
    "reason_exclusive_maximum": Text("less than {limit}", "mniej niż {limit}"),
    # --- options of the functions ----------------------------------------------------------
    "invalid_station": Text(
        "Invalid station code {station}; expected {pattern}",
        "Niepoprawny kod stacji {station}; oczekiwano {pattern}",
    ),
    "invalid_stations": Text(
        "Invalid station codes: {stations}",
        "Niepoprawne kody stacji: {stations}",
    ),
    "stations_not_list": Text(
        "stations must be a list of station codes",
        "stations musi być listą kodów stacji",
    ),
    "stations_outside": Text(
        "No series of the analyses holds the stations {stations}",
        "Żaden szereg analiz nie obejmuje stacji {stations}",
    ),
    "invalid_workers": Text(
        "workers must be a positive integer, not {workers}",
        "workers musi być dodatnią liczbą całkowitą, a nie {workers}",
    ),
    "invalid_timeout": Text(
        "timeout must be a positive number of seconds, not {timeout}",
        "timeout musi być dodatnią liczbą sekund, a nie {timeout}",
    ),
    "analyses_not_list": Text(
        "analyses must be a list of analysis ids",
        "analyses musi być listą identyfikatorów analiz",
    ),
    "no_analyses": Text(
        "analyses must name at least one analysis",
        "analyses musi wskazywać co najmniej jedną analizę",
    ),
    "unknown_analyses": Text(
        "Unknown analyses: {analyses}",
        "Nieznane analizy: {analyses}",
    ),
    # --- building ------------------------------------------------------------------------
    "no_series": Text(
        "The data root holds no series to analyse",
        "Katalog danych nie zawiera szeregów do analizy",
    ),
    "station_computed": Text(
        "Analyses of the station {station} computed",
        "Obliczono analizy stacji {station}",
    ),
    "station_carried": Text(
        "Analyses of the station {station} carried forward",
        "Przeniesiono analizy stacji {station}",
    ),
    "station_resumed": Text(
        "Analyses of the station {station} taken from an interrupted build",
        "Przejęto analizy stacji {station} z przerwanej budowy",
    ),
    "version_unchanged": Text(
        "The analyses of {provider} are unchanged",
        "Analizy {provider} bez zmian",
    ),
    "version_collision": Text(
        "An analyses version directory collision: {path}",
        "Kolizja katalogu wersji analiz: {path}",
    ),
    "plan_current": Text(
        "The analyses of {provider} are current ({stations} stations, {results} analyses)",
        "Analizy {provider} są aktualne ({stations} stacji, {results} analiz)",
    ),
    "plan_build": Text(
        "A new analyses version of {provider}: {computed} stations computed, {carried} carried forward, {resumed} taken from an interrupted build; {results_computed} analyses computed, {results_carried} carried forward",
        "Nowa wersja analiz {provider}: {computed} stacji do obliczenia, {carried} do przeniesienia, {resumed} do przejęcia z przerwanej budowy; {results_computed} analiz do obliczenia, {results_carried} do przeniesienia",
    ),
    # --- reading -----------------------------------------------------------------------
    "no_version": Text(
        "The data root holds no analyses of {provider}",
        "Katalog danych nie zawiera analiz {provider}",
    ),
    "hint_build": Text(
        "Compute them: obserwator analyses build",
        "Oblicz je: obserwator analyses build",
    ),
    "version_not_found": Text(
        "No analyses version at {version}",
        "Brak wersji analiz w {version}",
    ),
    "station_not_in_version": Text(
        "The analyses version {version} holds no station {station}",
        "Wersja analiz {version} nie obejmuje stacji {station}",
    ),
    "analysis_not_stored": Text(
        "The station {station} has no stored analysis {analysis}",
        "Stacja {station} nie ma zapisanej analizy {analysis}",
    ),
    "withheld_zones": Text(
        "Rybczyński's zones stored here are withheld: the upper limit of the medium "
        "zone was computed by a wrong rule. They come back corrected with the next "
        "build of the analyses.",
        "Zapisane tu strefy Rybczyńskiego są wstrzymane: górna granica strefy średniej "
        "była liczona według błędnej reguły. Wrócą poprawione przy następnym liczeniu "
        "analiz.",
    ),
    "build_collapsed": Text(
        "{provider}: {lost} of the {before} computed results that were good in the "
        "current version failed with {programs}, so the current version stays",
        "{provider}: {lost} z {before} policzonych wyników, dobrych w bieżącej wersji, "
        "nie udało się policzyć ({programs}), więc bieżąca wersja zostaje",
    ),
    "broken_version": Text(
        "A broken analyses version {path}: {reason}",
        "Uszkodzona wersja analiz {path}: {reason}",
    ),
    "missing_file": Text("a missing file", "brak pliku"),
    "checksum_mismatch": Text(
        "{name} does not match its SHA-256",
        "{name} nie zgadza się ze swoją sumą SHA-256",
    ),
    "unknown_schema": Text("an unknown document schema", "nieznany schemat dokumentu"),
    "not_analyses_version": Text(
        "the sidecar names no analyses version of the provider",
        "plik metadanych nie opisuje wersji analiz tego dostawcy",
    ),
    "export_progress": Text(
        "Analyses of the station {station}",
        "Analizy stacji {station}",
    ),
    "exported": Text(
        "Exported the analyses of the station {station}",
        "Wyeksportowano analizy stacji {station}",
    ),
    # --- on the fly ------------------------------------------------------------------------
    "not_applicable": Text(
        "The series of the station {station} do not allow the analysis {analysis}",
        "Szeregi stacji {station} nie pozwalają na analizę {analysis}",
    ),
    "private": Text(
        "The analysis {analysis} is not served by this server: it reads {dataset}, "
        "whose data are private ([obserwator.capture]); the command line gives it",
        "Ten serwer nie udostępnia analizy {analysis}: czyta ona {dataset}, a te dane są "
        "prywatne ([obserwator.capture]); podaje ją wiersz poleceń",
    ),
    "stored_only": Text(
        "The analysis {analysis} is not computed on request: it reads every month of an "
        "hourly series or of a platform's profiles",
        "Analizy {analysis} nie liczymy na żądanie: czyta wszystkie miesiące szeregu "
        "godzinowego albo profili platformy",
    ),
    "hint_stored_only": Text(
        "Read the stored result: obserwator analyses read",
        "Odczytaj zapisany wynik: obserwator analyses read",
    ),
    "no_month_version": Text(
        "a month that an analysis was computed from is not there",
        "brakuje miesiąca, z którego policzono analizę",
    ),
    "dependency_without_result": Text(
        "The analysis {analysis} takes a number of another analysis, which gave none: {reason}",
        "Analiza {analysis} bierze liczbę z innej analizy, która jej nie dała: {reason}",
    ),
    "no_value": Text("no value", "brak wartości"),
    # --- titles of the analyses ---------------------------------------------------------
    "title_characteristic_h": Text(
        "Characteristic water levels (first and second degree)",
        "Stany charakterystyczne (I i II stopnia)",
    ),
    "title_characteristic_q": Text(
        "Characteristic discharges (first and second degree)",
        "Przepływy charakterystyczne (I i II stopnia)",
    ),
    "title_characteristic_t": Text(
        "Characteristic water temperatures (first and second degree)",
        "Charakterystyczne temperatury wody (I i II stopnia)",
    ),
    "title_half_years_h": Text(
        "Characteristic water levels from IMGW-PIB's half-years or those computed "
        "for ČHMÚ",
        "Stany charakterystyczne z półroczy IMGW-PIB albo obliczonych dla ČHMÚ",
    ),
    "title_half_years_q": Text(
        "Characteristic discharges from IMGW-PIB's half-years or those computed for "
        "ČHMÚ",
        "Przepływy charakterystyczne z półroczy IMGW-PIB albo obliczonych dla ČHMÚ",
    ),
    "title_half_years_t": Text(
        "Characteristic water temperatures from IMGW-PIB's half-years or those "
        "computed for ČHMÚ",
        "Charakterystyczne temperatury wody z półroczy IMGW-PIB albo obliczonych dla "
        "ČHMÚ",
    ),
    "title_events_h_swx": Text(
        "Days and events at or above SWW", "Dni i epizody od SWW wzwyż"
    ),
    "title_events_h_ssx": Text(
        "Days and events at or above SSW", "Dni i epizody od SSW wzwyż"
    ),
    "title_events_h_snx": Text(
        "Days and events below SNW", "Dni i epizody poniżej SNW"
    ),
    "title_events_q_swx": Text(
        "Days and events at or above SWQ", "Dni i epizody od SWQ wzwyż"
    ),
    "title_events_q_ssx": Text(
        "Days and events at or above SSQ", "Dni i epizody od SSQ wzwyż"
    ),
    "title_events_q_snx": Text(
        "Days and events below SNQ", "Dni i epizody poniżej SNQ"
    ),
    "title_events_h_spa1": Text(
        "Days and events of H at or above ČHMÚ's SPA 1",
        "Dni i epizody H od SPA 1 ČHMÚ wzwyż",
    ),
    "title_events_h_spa2": Text(
        "Days and events of H at or above ČHMÚ's SPA 2",
        "Dni i epizody H od SPA 2 ČHMÚ wzwyż",
    ),
    "title_events_h_spa3": Text(
        "Days and events of H at or above ČHMÚ's SPA 3",
        "Dni i epizody H od SPA 3 ČHMÚ wzwyż",
    ),
    "title_events_h_q50": Text(
        "Days and events of H at or above ČHMÚ's level of Q50",
        "Dni i epizody H od poziomu Q50 ČHMÚ wzwyż",
    ),
    "title_events_h_drought": Text(
        "Days and events of H below ČHMÚ's drought level",
        "Dni i epizody H poniżej progu suszy ČHMÚ",
    ),
    "title_events_q_spa1": Text(
        "Days and events of Q at or above ČHMÚ's SPA 1",
        "Dni i epizody Q od SPA 1 ČHMÚ wzwyż",
    ),
    "title_events_q_spa2": Text(
        "Days and events of Q at or above ČHMÚ's SPA 2",
        "Dni i epizody Q od SPA 2 ČHMÚ wzwyż",
    ),
    "title_events_q_spa3": Text(
        "Days and events of Q at or above ČHMÚ's SPA 3",
        "Dni i epizody Q od SPA 3 ČHMÚ wzwyż",
    ),
    "title_events_q_q50": Text(
        "Days and events of Q at or above ČHMÚ's Q50",
        "Dni i epizody Q od Q50 ČHMÚ wzwyż",
    ),
    "title_events_q_drought": Text(
        "Days and events of Q below ČHMÚ's drought level",
        "Dni i epizody Q poniżej progu suszy ČHMÚ",
    ),
    "title_rating_curve": Text(
        "Rating curve of the last ten years",
        "Krzywa natężenia przepływu ostatnich dziesięciu lat",
    ),
    "title_rating_periods": Text(
        "Rating curves of ten-year periods",
        "Krzywe natężenia przepływu okresów dziesięcioletnich",
    ),
    "title_flood_frequency": Text(
        "Maximum discharges of a given probability",
        "Przepływy maksymalne o danym prawdopodobieństwie",
    ),
    "title_low_flow": Text(
        "Minimum discharges of a given probability",
        "Przepływy minimalne o danym prawdopodobieństwie",
    ),
    "title_homogeneity": Text(
        "Homogeneity of the annual maxima", "Jednorodność maksimów rocznych"
    ),
    "title_homogeneity_winter": Text(
        "Homogeneity of the winter half-year maxima (XI–IV)",
        "Jednorodność maksimów półrocza zimowego (XI–IV)",
    ),
    "title_homogeneity_summer": Text(
        "Homogeneity of the summer half-year maxima (V–X)",
        "Jednorodność maksimów półrocza letniego (V–X)",
    ),
    "title_low_flow_sequences": Text(
        "Low-flow periods below SNQ", "Niżówki poniżej SNQ"
    ),
    "title_low_flow_sequences_h": Text(
        "Low-water periods below SNW", "Niżówki stanów poniżej SNW"
    ),
    "title_duration_h": Text(
        "Duration curve and classes of water levels",
        "Krzywa czasu trwania i klasy stanów wody",
    ),
    "title_duration_q": Text(
        "Duration curve and classes of discharges",
        "Krzywa czasu trwania i klasy przepływów",
    ),
    "title_water_level_zones": Text(
        "Water level zones after Rybczyński", "Strefy stanów wody wg Rybczyńskiego"
    ),
    "title_daily_h": Text(
        "Water levels of each day of the year",
        "Stany wody w poszczególnych dniach roku",
    ),
    "title_daily_q": Text(
        "Discharges of each day of the year", "Przepływy w poszczególnych dniach roku"
    ),
    "title_daily_t": Text(
        "Water temperatures of each day of the year",
        "Temperatury wody w poszczególnych dniach roku",
    ),
    "title_monthly_h": Text(
        "Monthly statistics of water levels", "Statystyki miesięczne stanów wody"
    ),
    "title_monthly_q": Text(
        "Monthly statistics of discharges", "Statystyki miesięczne przepływów"
    ),
    "title_monthly_t": Text(
        "Monthly statistics of water temperature",
        "Statystyki miesięczne temperatury wody",
    ),
    "title_regime": Text(
        "River regime: Pardé coefficients and the regime type",
        "Reżim rzeki: współczynniki Pardégo i typ reżimu",
    ),
    "title_seasonality_max": Text(
        "Seasonality of the annual maxima", "Sezonowość maksimów rocznych"
    ),
    "title_seasonality_min": Text(
        "Seasonality of the annual minima", "Sezonowość minimów rocznych"
    ),
    "title_seasonality_h_max": Text(
        "Seasonality of the annual maximum water levels",
        "Sezonowość maksymalnych rocznych stanów wody",
    ),
    "title_seasonality_h_min": Text(
        "Seasonality of the annual minimum water levels",
        "Sezonowość minimalnych rocznych stanów wody",
    ),
    "title_harmonics_t": Text(
        "Annual cycle of water temperature (harmonics)",
        "Cykl roczny temperatury wody (harmoniki)",
    ),
    "title_events_t_ge15": Text(
        "Days with water temperature of 15 °C or more",
        "Dni z temperaturą wody od 15 °C",
    ),
    "title_events_t_ge20": Text(
        "Days with water temperature of 20 °C or more",
        "Dni z temperaturą wody od 20 °C",
    ),
    "title_events_t_ge25": Text(
        "Days with water temperature of 25 °C or more",
        "Dni z temperaturą wody od 25 °C",
    ),
    "title_events_t_lt1": Text(
        "Days with water temperature below 1 °C", "Dni z temperaturą wody poniżej 1 °C"
    ),
    "title_runoff_volume": Text("Runoff volumes", "Objętości odpływu"),
    "title_baseflow": Text(
        "Baseflow and the baseflow index", "Przepływ podziemny i wskaźnik BFI"
    ),
    "title_trend_q_max": Text("Trend of WQ", "Trend WQ"),
    "title_trend_q_mean": Text("Trend of SQ", "Trend SQ"),
    "title_trend_q_min": Text("Trend of NQ", "Trend NQ"),
    "title_trend_h_max": Text("Trend of WW", "Trend WW"),
    "title_trend_h_mean": Text("Trend of SW", "Trend SW"),
    "title_trend_h_min": Text("Trend of NW", "Trend NW"),
    "title_trend_t_max": Text(
        "Trend of the annual maximum water temperature",
        "Trend rocznej maksymalnej temperatury wody",
    ),
    "title_trend_t_mean": Text(
        "Trend of the annual mean water temperature",
        "Trend rocznej średniej temperatury wody",
    ),
    "title_trend_t_min": Text(
        "Trend of the annual minimum water temperature",
        "Trend rocznej minimalnej temperatury wody",
    ),
    "title_trend_q_winter_max": Text(
        "Trend of WQ of the winter half-year (XI–IV)",
        "Trend WQ półrocza zimowego (XI–IV)",
    ),
    "title_trend_q_winter_mean": Text(
        "Trend of SQ of the winter half-year (XI–IV)",
        "Trend SQ półrocza zimowego (XI–IV)",
    ),
    "title_trend_q_winter_min": Text(
        "Trend of NQ of the winter half-year (XI–IV)",
        "Trend NQ półrocza zimowego (XI–IV)",
    ),
    "title_trend_q_summer_max": Text(
        "Trend of WQ of the summer half-year (V–X)", "Trend WQ półrocza letniego (V–X)"
    ),
    "title_trend_q_summer_mean": Text(
        "Trend of SQ of the summer half-year (V–X)", "Trend SQ półrocza letniego (V–X)"
    ),
    "title_trend_q_summer_min": Text(
        "Trend of NQ of the summer half-year (V–X)", "Trend NQ półrocza letniego (V–X)"
    ),
    "title_trend_h_winter_max": Text(
        "Trend of WW of the winter half-year (XI–IV)",
        "Trend WW półrocza zimowego (XI–IV)",
    ),
    "title_trend_h_winter_mean": Text(
        "Trend of SW of the winter half-year (XI–IV)",
        "Trend SW półrocza zimowego (XI–IV)",
    ),
    "title_trend_h_winter_min": Text(
        "Trend of NW of the winter half-year (XI–IV)",
        "Trend NW półrocza zimowego (XI–IV)",
    ),
    "title_trend_h_summer_max": Text(
        "Trend of WW of the summer half-year (V–X)", "Trend WW półrocza letniego (V–X)"
    ),
    "title_trend_h_summer_mean": Text(
        "Trend of SW of the summer half-year (V–X)", "Trend SW półrocza letniego (V–X)"
    ),
    "title_trend_h_summer_min": Text(
        "Trend of NW of the summer half-year (V–X)", "Trend NW półrocza letniego (V–X)"
    ),
    "title_precipitation_sums": Text(
        "Precipitation sums, normal and anomaly", "Sumy opadów, normalna i anomalia"
    ),
    "title_precipitation_maxima": Text(
        "Maximum precipitation of 1 to 10 days", "Maksymalne opady 1–10 dni"
    ),
    "title_precipitation_days": Text("Days with precipitation", "Dni z opadem"),
    "title_precipitation_intensity": Text(
        "Mean precipitation and wet-day intensity",
        "Średni opad i natężenie dnia z opadem",
    ),
    "title_precipitation_heavy": Text(
        "Share of heavy precipitation", "Udział opadów dużych"
    ),
    "title_precipitation_seasonality": Text(
        "Seasonality of precipitation", "Sezonowość opadów"
    ),
    "title_precipitation_quantiles": Text(
        "Maximum daily precipitation of a given probability",
        "Maksymalny opad dobowy o danym prawdopodobieństwie",
    ),
    "title_precipitation_quantiles_2d": Text(
        "Maximum 2-day precipitation of a given probability",
        "Maksymalny opad 2-dniowy o danym prawdopodobieństwie",
    ),
    "title_precipitation_quantiles_3d": Text(
        "Maximum 3-day precipitation of a given probability",
        "Maksymalny opad 3-dniowy o danym prawdopodobieństwie",
    ),
    "title_precipitation_quantiles_5d": Text(
        "Maximum 5-day precipitation of a given probability",
        "Maksymalny opad 5-dniowy o danym prawdopodobieństwie",
    ),
    "title_precipitation_quantiles_10d": Text(
        "Maximum 10-day precipitation of a given probability",
        "Maksymalny opad 10-dniowy o danym prawdopodobieństwie",
    ),
    "title_spells_dry": Text("Dry spells", "Okresy bezopadowe"),
    "title_spells_wet": Text("Wet spells", "Okresy z opadem"),
    "title_spi": Text(
        "Standardized precipitation index (SPI) and relative precipitation",
        "Wskaźnik standaryzowanego opadu (SPI) i opad względny",
    ),
    "title_temperature_means": Text(
        "Air temperature: means, extremes, normal and anomaly",
        "Temperatura powietrza: średnie, ekstrema, normalna i anomalia",
    ),
    "title_temperature_days": Text(
        "Characteristic days of air temperature",
        "Dni charakterystyczne temperatury powietrza",
    ),
    "title_temperature_degree_days": Text(
        "Growing and heating degree days", "Stopniodni wegetacji i ogrzewania"
    ),
    "title_temperature_range": Text(
        "Daily range of air temperature", "Dobowa amplituda temperatury powietrza"
    ),
    "title_harmonics_tmean": Text(
        "Annual cycle of air temperature (harmonics)",
        "Cykl roczny temperatury powietrza (harmoniki)",
    ),
    "title_hydrothermal": Text(
        "Sielianinov's hydrothermal coefficient",
        "Współczynnik hydrotermiczny Sielianinowa",
    ),
    "title_snow": Text("Snow cover", "Pokrywa śnieżna"),
    "title_wind_rose": Text("Wind rose", "Róża wiatrów"),
    "title_wind_rose_seasons": Text(
        "Wind roses by season", "Róże wiatrów według pór roku"
    ),
    "title_sea_wind_rose": Text("Wind rose above the sea", "Róża wiatrów nad morzem"),
    "title_sea_wind_rose_seasons": Text(
        "Wind roses above the sea by season",
        "Róże wiatrów nad morzem według pór roku",
    ),
    "title_wave_rose": Text("Wave rose", "Róża fal"),
    "title_wave_rose_seasons": Text("Wave roses by season", "Róże fal według pór roku"),
    "title_current_rose": Text(
        "Current roses by depth", "Róże prądów według głębokości"
    ),
    "title_profile_monthly": Text(
        "Monthly depth profiles of temperature, salinity and density",
        "Miesięczne profile temperatury, zasolenia i gęstości",
    ),
    "title_trend_precipitation_sums": Text(
        "Trend of the annual precipitation sums", "Trend rocznych sum opadów"
    ),
    "title_trend_precipitation_maxima": Text(
        "Trend of the annual maximum daily precipitation",
        "Trend rocznych maksimów opadu dobowego",
    ),
    "title_trend_precipitation_days": Text(
        "Trend of the days with precipitation of 10 mm or more",
        "Trend liczby dni z opadem od 10 mm",
    ),
    "title_trend_spells_dry": Text(
        "Trend of the longest dry spell", "Trend najdłuższego okresu bezopadowego"
    ),
    "title_trend_temperature_means": Text(
        "Trend of the annual mean air temperature",
        "Trend rocznej średniej temperatury powietrza",
    ),
    "title_trend_frost_days": Text(
        "Trend of the frost days", "Trend liczby dni z przymrozkiem"
    ),
    "title_trend_summer_days": Text(
        "Trend of the summer days", "Trend liczby dni gorących"
    ),
    "level_definition_changed": Text(
        "The years cross {day}: from that day IMGW-PIB's daily water level is the mean "
        "of the day, before it mostly the reading of 06:00 UTC. The provider does not "
        "document it, and the change alone can shift the extremes and the result",
        "Lata obejmują {day}: od tego dnia dobowy stan wody IMGW-PIB jest średnią doby, "
        "wcześniej był przeważnie odczytem z 6:00 UTC. Dostawca tego nie opisuje, a "
        "sama ta zmiana może przesunąć ekstrema i wynik",
    ),
    "level_datum_step": Text(
        "The levels step for good at {steps}: the gauge zero or the height system "
        "changed, or the river there did. The levels before and after are not "
        "comparable, and the result mixes them",
        "Stany zmieniają się trwale skokiem: {steps}. Zmieniło się zero wodowskazu albo "
        "układ wysokości, albo samo koryto. Stanów sprzed i po skoku nie można "
        "porównywać, a wynik je łączy",
    ),
    "provider_errors": Text(
        "Values of {variables} that the provider published and that are "
        "wrong are left out of the series ({dataset})",
        "W szeregu ({dataset}) pominięto wartości {variables}, które dostawca "
        "opublikował, a które są błędne",
    ),
}
