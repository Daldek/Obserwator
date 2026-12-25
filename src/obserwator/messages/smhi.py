"""Messages of SMHI's provider ``SMHI`` (ADR-048): its parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_gzip": Text(
        "the stored file is no gzip-compressed answer: {problem}",
        "zapisany plik nie jest skompresowaną gzip odpowiedzią: {problem}",
    ),
    "not_json": Text("it is no JSON in UTF-8", "to nie jest JSON w UTF-8"),
    "not_utf8": Text("it is no UTF-8 text", "to nie jest tekst UTF-8"),
    "not_object": Text("it is no JSON object", "to nie jest obiekt JSON"),
    "not_parameter_list": Text(
        "it is no parameter's station list (key, station)",
        "to nie jest wykaz stacji parametru (key, station)",
    ),
    "list_without_api": Text(
        "no link of the list names the API of metobs or hydroobs",
        "żaden link wykazu nie wskazuje API metobs ani hydroobs",
    ),
    "station_without_id": Text("a station without its id", "stacja bez identyfikatora"),
    "station_without_active": Text(
        "a station without active (true or false)",
        "stacja bez active (true albo false)",
    ),
    "not_period": Text(
        "it is no period of a station (data)", "to nie jest okres stacji (data)"
    ),
    "not_data": Text(
        "it is no data of a station (station, parameter, value)",
        "to nie są dane stacji (station, parameter, value)",
    ),
    "csv_station": Text(
        "the station block (Stationsnamn, Stationsnummer or StationsId) is missing or "
        "changed",
        "brak bloku stacji (Stationsnamn, Stationsnummer albo StationsId) albo jest "
        "zmieniony",
    ),
    "csv_parameter": Text(
        "the parameter block (Parameternamn) is missing or changed",
        "brak bloku parametru (Parameternamn) albo jest zmieniony",
    ),
    "csv_columns": Text(
        "the header of the values (Datum, Tid (UTC), Kvalitet or Från Datum Tid (UTC), "
        "Till Datum Tid (UTC), Representativt dygn) is missing or changed",
        "brak nagłówka wartości (Datum, Tid (UTC), Kvalitet albo Från Datum Tid (UTC), "
        "Till Datum Tid (UTC), Representativt dygn) albo jest zmieniony",
    ),
    "csv_short_row": Text(
        "a row without its value and quality code",
        "wiersz bez wartości i kodu jakości",
    ),
    "not_number": Text("{value} is no number", "{value} nie jest liczbą"),
    "not_quality": Text(
        "{value} is no quality code (G, Y, O)",
        "{value} nie jest kodem jakości (G, Y, O)",
    ),
    "not_time": Text("{value} is no time", "{value} nie jest czasem"),
    "no_station_list": Text(
        "The raw root {root} holds no station list of {dataset}: its parameters' lists "
        "name the stations and their files",
        "Surowy magazyn {root} nie ma wykazu stacji {dataset}: wykazy jego parametrów "
        "wskazują stacje i ich pliki",
    ),
    "station_not_listed": Text(
        "{code}: no stored station list of a parameter of {key} names the station",
        "{code}: żaden zapisany wykaz stacji parametru zbioru {key} nie wymienia "
        "stacji",
    ),
    "station_of_other_api": Text(
        "{code} is a station of SMHI's other API: {key} holds no file of it",
        "{code} to stacja drugiego API SMHI: zbiór {key} nie ma jej plików",
    ),
    "other_file": Text(
        "{url}: the answer is no file of the station and parameter asked",
        "{url}: odpowiedź nie jest plikiem żądanej stacji i parametru",
    ),
    "other_unit": Text(
        "{url}: the values are in {unit!r}, not in {expected!r}",
        "{url}: wartości są w {unit!r}, a nie w {expected!r}",
    ),
}
