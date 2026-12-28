"""Messages of ``store/columns.py``: what each column of a file of a series holds."""

from obserwator.messages import Text

MESSAGES = {
    "joined": Text("{first}. {second}", "{first}. {second}"),
    "listed": Text("{first}; {second}", "{first}; {second}"),
    # --- the time -----------------------------------------------------------------------
    "date_day": Text(
        "The day of the measurement as the provider counts it; its hours stand with "
        "each variable",
        "Dzień pomiaru według dostawcy; godziny doby są podane przy każdej zmiennej",
    ),
    "date_week": Text("The day of the reading", "Dzień odczytu"),
    "date_month": Text("The first day of the month", "Pierwszy dzień miesiąca"),
    "date_half_year": Text("The first day of the period", "Pierwszy dzień okresu"),
    "time": Text(
        "The start of the hour, in UTC",
        "Początek godziny, w czasie UTC",
    ),
    "year_hydrological": Text(
        "Repeats hydro_year, the hydrological year",
        "Powtarza hydro_year, rok hydrologiczny",
    ),
    "year_calendar": Text(
        "Repeats calendar_year, the calendar year",
        "Powtarza calendar_year, rok kalendarzowy",
    ),
    "hydro_year": Text(
        "The hydrological year: 1 November to 31 October, named after the year it ends in",
        "Rok hydrologiczny: od 1 listopada do 31 października, oznaczony rokiem, w którym "
        "się kończy",
    ),
    "calendar_year": Text("The calendar year", "Rok kalendarzowy"),
    "period": Text("The period of the row", "Okres, którego dotyczy wiersz"),
    "period_winter": Text(
        "the winter half-year, November to April",
        "półrocze zimowe, od listopada do kwietnia",
    ),
    "period_summer": Text(
        "the summer half-year, May to October",
        "półrocze letnie, od maja do października",
    ),
    "period_annual": Text("the whole hydrological year", "cały rok hydrologiczny"),
    # --- the hours of a day ---------------------------------------------------------------
    "day": Text("The hours of the day: {what}", "Godziny doby: {what}"),
    "day_unknown": Text("the provider does not say", "dostawca ich nie podaje"),
    "day_midnight": Text("00:00 to 24:00 UTC", "od 0:00 do 24:00 UTC"),
    "day_reading": Text(
        "one reading at {start} UTC", "jeden odczyt o godzinie {start} UTC"
    ),
    "day_start": Text(
        "from {start} UTC of the day in the column date to {start} UTC of the next day",
        "od {start} UTC dnia z kolumny date do {start} UTC dnia następnego",
    ),
    "day_end": Text(
        "from {start} UTC of the day before to {start} UTC of the day in the column date",
        "od {start} UTC dnia poprzedniego do {start} UTC dnia z kolumny date",
    ),
    "day_until": Text("until {day}: {what}", "do {day}: {what}"),
    "day_from": Text("from {day}: {what}", "od {day}: {what}"),
    # --- the columns of a variable --------------------------------------------------------
    "value": Text(
        "{definition}; empty without a value",
        "{definition}; puste, gdy nie ma wartości",
    ),
    "flag": Text(
        "What the value of {name}, or its absence, means",
        "Co oznacza wartość {name} albo jej brak",
    ),
    "flag_value": Text("a value the provider gives", "wartość podana przez dostawcę"),
    "flag_missing": Text(
        "no value; the value's cell is empty", "brak wartości; pole wartości jest puste"
    ),
    "flag_no_phenomenon": Text(
        "the phenomenon did not occur; the value is 0",
        "zjawisko nie wystąpiło; wartość wynosi 0",
    ),
    "flag_accumulated": Text(
        "a sum of several days, given on the last of them",
        "suma z kilku dni, podana w ostatnim z nich",
    ),
    "flag_provider_error": Text(
        "the provider gave a value known to be wrong; the value's cell is empty",
        "dostawca podał wartość, o której wiadomo, że jest błędna; pole wartości jest "
        "puste",
    ),
    "tier": Text(
        "Whether the value of {name} is verified; empty without a value",
        "Czy wartość {name} jest zweryfikowana; puste, gdy nie ma wartości",
    ),
    "tier_verified": Text("verified data", "dane zweryfikowane"),
    "tier_telemetry": Text(
        "telemetry, unverified data", "telemetria, dane niezweryfikowane"
    ),
    "tier_operational": Text(
        "the provider's current data, unverified",
        "bieżące dane dostawcy, niezweryfikowane",
    ),
    "quality": Text(
        "The provider's code of the quality of {name}, unchanged",
        "Kod jakości wartości {name} nadany przez dostawcę, bez zmian",
    ),
    "source_flag": Text(
        "The provider's own mark of the value of {name}, unchanged; empty without one",
        "Oznaczenie wartości {name} nadane przez dostawcę, bez zmian; puste, gdy go nie "
        "ma",
    ),
    "start": Text(
        "When the extreme value of {name} occurred, or began for the first time",
        "Kiedy wystąpiła wartość skrajna {name} albo kiedy pierwszy raz się zaczęła",
    ),
    "end": Text(
        "When the extreme value of {name} ended for the last time",
        "Kiedy wartość skrajna {name} ostatni raz się skończyła",
    ),
    "occurrences": Text(
        "How many times the provider's list has the extreme value of {name}",
        "Ile razy wartość skrajna {name} występuje w wykazie dostawcy",
    ),
    "start_precision": Text(
        "How exactly the provider gives the time in {name}_start",
        "Z jaką dokładnością dostawca podaje czas w {name}_start",
    ),
    "end_precision": Text(
        "How exactly the provider gives the time in {name}_end",
        "Z jaką dokładnością dostawca podaje czas w {name}_end",
    ),
    "precision_year": Text("the year", "rok"),
    "precision_month": Text("the month", "miesiąc"),
    "precision_day": Text("the day", "dzień"),
    "precision_hour": Text("the hour", "godzina"),
    "precision_minute": Text("the minute", "minuta"),
    "time_zone": Text(
        "The time zone of the hours in {name}_start and {name}_end; empty where they "
        "have no hour",
        "Strefa czasowa godzin w {name}_start i {name}_end; puste, gdy nie ma w nich "
        "godziny",
    ),
    "time_zone_unknown": Text(
        "the provider does not say the zone", "dostawca nie podaje strefy"
    ),
    "attribution": Text(
        "The source to name wherever the data are used, a sentence a row from the first "
        "one; not about the measurement of the row",
        "Źródło danych, które trzeba podać przy ich użyciu, po jednym zdaniu w wierszu "
        "od pierwszego; nie dotyczy pomiaru z tego wiersza",
    ),
    "terms_notice": Text(
        "The provider's terms of use, a sentence a row from the first one; not about the "
        "measurement of the row",
        "Warunki korzystania z danych dostawcy, po jednym zdaniu w wierszu od "
        "pierwszego; nie dotyczą pomiaru z tego wiersza",
    ),
    # --- HEC ------------------------------------------------------------------------------
    "flow": Text("The discharge", "Przepływ"),
    "stage_elevation": Text(
        "The water level as an elevation: H plus the gauge zero of the station, in the "
        "height system of that zero",
        "Stan wody jako rzędna: H plus zero wodowskazu stacji, w układzie wysokości "
        "tego zera",
    ),
    "stage_gauge": Text(
        "The water level above the gauge zero, not an elevation",
        "Stan wody nad zerem wodowskazu, nie rzędna",
    ),
    "stage_either": Text(
        "The water level: an elevation (H plus the gauge zero, in the height system of "
        "that zero) where the station has a gauge zero, else above the gauge zero",
        "Stan wody: rzędna (H plus zero wodowskazu, w układzie wysokości tego zera), "
        "gdy zero wodowskazu stacji jest znane, inaczej nad zerem wodowskazu",
    ),
    "hec_mean": Text(
        "The mean of a day (HEC's type PER-AVER), stamped at the end of the day",
        "Średnia z doby (w HEC typ PER-AVER), z czasem końca doby",
    ),
    "hec_instant": Text(
        "The value at its hour (HEC's type INST-VAL), in {tz}",
        "Wartość z danej godziny (w HEC typ INST-VAL), w czasie {tz}",
    ),
    "part_a": Text("The river", "Rzeka"),
    "part_b": Text("The station's code and name", "Kod i nazwa stacji"),
    "part_c": Text(
        "STAGE is the water level, FLOW the discharge",
        "STAGE to stan wody, FLOW to przepływ",
    ),
    "part_d": Text(
        "The start of a block of the record, set by the DSS format",
        "Początek bloku danych, nadany przez format DSS",
    ),
    "part_e_day": Text("The interval of the values: a day", "Krok danych: jedna doba"),
    "part_e_hour": Text(
        "The interval of the values: an hour", "Krok danych: jedna godzina"
    ),
    "part_f": Text(
        "The program that wrote the file and its version; {words} behind them when any "
        "value is operational data, unverified",
        "Program, który zapisał plik, i jego wersja; dopisek {words}, gdy choć jedna "
        "wartość to dane operacyjne, niezweryfikowane",
    ),
    "needs_program": Text(
        "{option} belongs to the files of series hec: give program too",
        "{option} należy do plików series hec: podaj też program",
    ),
    "not_with_program": Text(
        "{option} belongs to the files of series export; program asks for one of series "
        "hec",
        "{option} należy do plików series export; program oznacza plik series hec",
    ),
    # --- the providers' own codes, by their dictionaries --------------------------------------
    "chmu_quality_0": Text("good value", "wartość dobrej jakości"),
    "chmu_quality_1": Text("suspect value", "wartość podejrzana"),
    "chmu_quality_2": Text(
        "value of low quality, suspect, not to be used yet",
        "wartość niskiej jakości, podejrzana, na razie nie należy jej używać",
    ),
    "chmu_quality_3": Text("estimated value", "wartość oszacowana"),
    "chmu_quality_4": Text("missing value", "brak wartości"),
    "chmu_quality_5": Text("quality unknown", "jakość nieznana"),
    "chmu_flag_artificial": Text(
        "affected by artificial snow", "pod wpływem sztucznego naśnieżania"
    ),
    "chmu_flag_patchy": Text("discontinuous snow cover", "nieciągła pokrywa śnieżna"),
    "chmu_flag_dusting": Text("a dusting of snow", "cienka warstwa śniegu"),
    "chmu_flag_impossible": Text("measurement not possible", "pomiar niemożliwy"),
    "chmu_flag_negative": Text(
        "a negative value on input", "ujemna wartość na wejściu"
    ),
    "chmu_flag_melted": Text("it fell and melted", "spadł i stopniał"),
    "chmu_flag_manual": Text(
        "the sum, exceptionally, from the manual gauge",
        "suma wyjątkowo z deszczomierza ręcznego",
    ),
    "chmu_flag_trace": Text(
        "an amount too small to measure", "ilość zbyt mała, by ją zmierzyć"
    ),
    "smhi_g": Text("controlled and approved", "sprawdzona i zatwierdzona"),
    "smhi_y": Text(
        "suspicious or roughly controlled", "podejrzana albo sprawdzona zgrubnie"
    ),
    "smhi_o": Text("uncontrolled", "niesprawdzona"),
    "syke_interpolated": Text("interpolated", "interpolowana"),
    "syke_comparison": Text("other comparison", "inne porównanie"),
    "syke_reduced": Text("reduced", "zredukowana"),
    "syke_doubtful": Text("possibly a wrong value", "wartość być może błędna"),
    "syke_partial": Text(
        "instantaneous values are missing", "brakuje wartości chwilowych"
    ),
    "syke_paper": Text(
        "read from the paper of a water level recorder",
        "odczytana z papieru limnigrafu",
    ),
    "syke_estimated": Text("estimated", "oszacowana"),
    "syke_second": Text(
        "observation of the second device", "obserwacja z drugiego przyrządu"
    ),
    "syke_third": Text(
        "observation of the third device", "obserwacja z trzeciego przyrządu"
    ),
}
