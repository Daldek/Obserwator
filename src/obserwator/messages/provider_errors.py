"""Messages of ``_provider_errors.py``: why a value a provider published is wrong."""

from obserwator.messages import Text

MESSAGES = {
    "pressure_surface_850": Text(
        "the height of the 850 hPa surface in metres, not a pressure",
        "wysokość powierzchni 850 hPa w metrach, a nie ciśnienie",
    ),
    "pressure_surface_925": Text(
        "the height of the 925 hPa surface in metres, not a pressure",
        "wysokość powierzchni 925 hPa w metrach, a nie ciśnienie",
    ),
    "damaged_missing_code": Text(
        "a damaged code of a missing value (99999.999), no discharge of any river",
        "uszkodzony kod braku danych (99999.999), a nie przepływ rzeki",
    ),
    "sunshine_longer_than_day": Text(
        "sunshine longer than the time from sunrise to sunset",
        "usłonecznienie dłuższe niż czas od wschodu do zachodu Słońca",
    ),
    "occurrence_not_0_1": Text(
        "neither 0 nor 1 in a field that says whether a phenomenon occurred",
        "ani 0, ani 1 w polu, które mówi, czy zjawisko wystąpiło",
    ),
    "duration_longer_than_day": Text(
        "more hours than a day has", "więcej godzin, niż ma doba"
    ),
    "fresh_snow_in_millimetres": Text(
        "fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, "
        "so the value is in millimetres, not centimetres",
        "świeży śnieg głębszy niż cała pokrywa śnieżna; pokrywa przyrosła o jedną "
        "dziesiątą tej wartości, więc jest ona w milimetrach, a nie centymetrach",
    ),
    "ground_minimum_too_low": Text(
        "a minimum temperature at the ground that Poland has never had, far below the "
        "air temperature of the day",
        "minimalna temperatura przy gruncie, jakiej w Polsce nigdy nie było, znacznie "
        "poniżej temperatury powietrza tego dnia",
    ),
    "ground_minimum_above_maximum": Text(
        "a minimum temperature at the ground above zero and more than 10 °C above the "
        "highest air temperature of the day",
        "minimalna temperatura przy gruncie powyżej zera i o ponad 10 °C wyższa od "
        "najwyższej temperatury powietrza tego dnia",
    ),
    "of_variable": Text(
        "{variable}, {n} from {first} to {last}: {why}",
        "{variable}, {n} od {first} do {last}: {why}",
    ),
    "joined": Text("{first}; {rest}", "{first}; {rest}"),
    "left_out": Text(
        "Values the provider published for the station {station} that are known to be "
        "wrong are given as no value (flag provider_error): {parts}",
        "Wartości, które dostawca opublikował dla stacji {station}, a o których "
        "wiadomo, że są błędne, podano jako brak (flaga provider_error): {parts}",
    ),
}
