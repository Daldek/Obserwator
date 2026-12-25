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
    "precipitation_above_country_record": Text(
        "more precipitation than ever fell in 24 hours in Sweden (276 mm, Fulufjället "
        "1997), from a gauge that gives such sums again and again",
        "więcej opadu, niż kiedykolwiek spadło w Szwecji w 24 godziny (276 mm, "
        "Fulufjället 1997), z przyrządu, który podaje takie sumy wielokrotnie",
    ),
    "temperature_in_centikelvin": Text(
        "hundredths of a kelvin, not degrees Celsius",
        "setne części kelwina, a nie stopnie Celsjusza",
    ),
    "missing_code_as_value": Text(
        "a code of no value written as a water level",
        "kod braku wartości zapisany jako stan wody",
    ),
    "not_a_level_of_the_gauge": Text(
        "a number that cannot be a water level of the gauge",
        "liczba, która nie może być stanem wody na tym wodowskazie",
    ),
    "more_water_than_fell": Text(
        "more water than had fallen on the catchment, in days without precipitation",
        "więcej wody, niż spadło na zlewnię, w dniach bez opadu",
    ),
    "interpolated_between_height_systems": Text(
        "no measurement: the provider interpolated between levels of two height systems",
        "nie jest to pomiar: dostawca interpolował między stanami w dwóch układach "
        "wysokości",
    ),
    "bound_precipitation": Text(
        "less than none, or more than ever fell anywhere in 24 hours (1825 mm, "
        "La Réunion 1966)",
        "mniej niż zero albo więcej, niż kiedykolwiek spadło gdziekolwiek w 24 godziny "
        "(1825 mm, Reunion 1966)",
    ),
    "bound_snow": Text(
        "a negative depth of snow, or a greater one than ever measured (1182 cm, "
        "Mount Ibuki 1927)",
        "ujemna grubość śniegu albo większa od największej zmierzonej (1182 cm, "
        "Ibuki 1927)",
    ),
    "bound_wind": Text(
        "a negative wind speed, or a gust stronger than any measured (113.2 m/s, "
        "Barrow Island 1996)",
        "ujemna prędkość wiatru albo poryw silniejszy od każdego zmierzonego "
        "(113,2 m/s, Barrow Island 1996)",
    ),
    "bound_wind_direction": Text(
        "no direction: outside 0 to 360 degrees",
        "nie jest to kierunek: poza zakresem od 0 do 360 stopni",
    ),
    "bound_air_temperature": Text(
        "an air temperature outside the extremes ever measured (-89.2 and 56.7 °C)",
        "temperatura powietrza spoza zmierzonych kiedykolwiek ekstremów (-89,2 i "
        "56,7 °C)",
    ),
    "bound_water_temperature": Text(
        "no temperature of a river or a lake: water there is never colder than -1 °C "
        "nor warmer than 45 °C",
        "nie jest to temperatura rzeki ani jeziora: woda nie bywa tam zimniejsza niż "
        "-1 °C ani cieplejsza niż 45 °C",
    ),
    "bound_sea_temperature": Text(
        "no temperature of the sea: its water freezes at about -1.9 °C and is never "
        "warmer than 45 °C",
        "nie jest to temperatura morza: jego woda zamarza w około -1,9 °C i nie bywa "
        "cieplejsza niż 45 °C",
    ),
    "bound_groundwater": Text(
        "no temperature of groundwater: below -1 or above 100 °C",
        "nie jest to temperatura wody podziemnej: poniżej -1 albo powyżej 100 °C",
    ),
    "of_variable": Text(
        "{variable}, {n} from {first} to {last}: {why}",
        "{variable}, {n} od {first} do {last}: {why}",
    ),
    "joined": Text("{first}; {rest}", "{first}; {rest}"),
    "left_out": Text(
        "Values the provider published for the station {station} that are "
        "wrong are given as no value (flag provider_error): {parts}",
        "Wartości, które dostawca opublikował dla stacji {station}, a które "
        "są błędne, podano jako brak (flaga provider_error): {parts}",
    ),
}
