"""Messages of LHMT's provider ``LHMT`` (ADR-049): its parsers and adapter."""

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
    "not_json": Text("it is no JSON: {problem}", "to nie jest JSON: {problem}"),
    "not_list": Text(
        "it is no JSON list of stations",
        "to nie jest lista stacji w JSON",
    ),
    "not_object": Text("it is no JSON object", "to nie jest obiekt JSON"),
    "station_not_object": Text(
        "a station is no JSON object",
        "stacja nie jest obiektem JSON",
    ),
    "bad_code": Text(
        "{code} is no code of an LHMT station (lower-case letters, digits, hyphens)",
        "{code} nie jest kodem stacji LHMT (małe litery, cyfry, łączniki)",
    ),
    "not_hydro_list": Text(
        "a station without its water body (waterBody): no list of LHMT's "
        "hydrological stations",
        "stacja bez akwenu (waterBody): to nie jest lista stacji hydrologicznych LHMT",
    ),
    "not_meteo_list": Text(
        "a station with a water body (waterBody): no list of LHMT's meteorological "
        "stations",
        "stacja z akwenem (waterBody): to nie jest lista stacji meteorologicznych LHMT",
    ),
    "mixed_list": Text(
        "some stations name their water body (waterBody) and some do not: neither of "
        "LHMT's lists",
        "część stacji podaje akwen (waterBody), a część nie: to żadna z list LHMT",
    ),
    "bad_name": Text(
        "a station's name or water body is no text",
        "nazwa stacji lub jej akwen nie jest tekstem",
    ),
    "bad_position": Text(
        "a station's position (coordinates) is no latitude and longitude",
        "położenie stacji (coordinates) nie jest szerokością i długością geograficzną",
    ),
    "no_stations": Text(
        "the list names no station",
        "lista nie wymienia żadnej stacji",
    ),
    "listed_twice": Text(
        "the list names these stations twice: {codes}",
        "lista wymienia dwukrotnie stacje: {codes}",
    ),
    "other_station": Text(
        "the answer is of the station {found}, not of {code} asked",
        "odpowiedź dotyczy stacji {found}, a nie zapytanej {code}",
    ),
    "bad_range": Text(
        "the station's range (observationsDataRange) is no first and last day or hour",
        "zakres danych stacji (observationsDataRange) nie jest pierwszym i ostatnim "
        "dniem ani godziną",
    ),
    "other_answer": Text(
        "an answer of another address than a {kind} station's range",
        "odpowiedź spod innego adresu niż zakres danych stacji ({kind})",
    ),
    "answered_twice": Text(
        "the station's range is answered twice",
        "zakres danych stacji występuje dwukrotnie",
    ),
    "answer_not_ok": Text(
        "an answer with the status {status}, neither 200 nor 404",
        "odpowiedź o statusie {status}, ani 200, ani 404",
    ),
    "no_observations": Text(
        "the answer has no list of observations",
        "odpowiedź nie ma listy obserwacji",
    ),
    "observation_not_object": Text(
        "an observation is no JSON object",
        "obserwacja nie jest obiektem JSON",
    ),
    "bad_value": Text(
        "a day, an hour or a value is not of its form",
        "dzień, godzina lub wartość nie ma swojej postaci",
    ),
    "day_of_other_month": Text(
        "a day is not of the month {month} asked",
        "dzień nie należy do zapytanego miesiąca {month}",
    ),
    "hour_of_other_day": Text(
        "an hour is not of the UTC day {day} asked",
        "godzina nie należy do zapytanej doby UTC {day}",
    ),
    "given_twice": Text(
        "{moment} is given twice",
        "{moment} występuje dwukrotnie",
    ),
    "no_ranges": Text(
        "The raw root {root} holds no ranges of the stations of {dataset}: they name "
        "the stations and their months or days",
        "Surowy magazyn {root} nie ma zakresów danych stacji {dataset}: wskazują one "
        "stacje i ich miesiące lub dni",
    ),
    "files_from_ranges": Text(
        "The files of {key} are named by the ranges of the stations a raw root holds: "
        "store check and store sync of a raw root give them",
        "Pliki zbioru {key} wskazują zakresy danych stacji zapisane w surowym "
        "magazynie: podają je store check i store sync surowego magazynu",
    ),
    "station_not_listed": Text(
        "{code}: the stored ranges give no data of this station for {key}",
        "{code}: zapisane zakresy danych nie podają danych tej stacji dla {key}",
    ),
    "other_file": Text(
        "{url} is no file of LHMT's station lists, ranges, months or days",
        "{url} nie jest plikiem list stacji, zakresów, miesięcy ani dni LHMT",
    ),
    "no_catalog": Text(
        "{provider} has no station catalog yet: its station lists and files are stored "
        "(store sync), a catalog of its stations is not built",
        "{provider} nie ma jeszcze katalogu stacji: jego listy stacji i pliki są "
        "zapisywane (store sync), katalog jego stacji nie jest budowany",
    ),
}
