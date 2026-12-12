"""Messages of the Environment Agency's provider ``EA`` (ADR-053): its parsers and adapter."""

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
        "it is no list of EA's stations (no items)",
        "to nie jest lista stacji EA (brak items)",
    ),
    "no_service": Text(
        "its meta names neither the Hydrology API nor the flood-monitoring API",
        "jej meta nie wskazuje ani Hydrology API, ani flood-monitoring API",
    ),
    "cut": Text(
        "the answer holds {limit} items, the most asked: it may be cut",
        "odpowiedź zawiera {limit} pozycji, tyle, ile zażądano: może być ucięta",
    ),
    "no_stations": Text(
        "the list names no station",
        "lista nie wymienia żadnej stacji",
    ),
    "no_notation": Text(
        "a station without its notation",
        "stacja bez notation",
    ),
    "bad_day": Text(
        "{value!r} is no day YYYY-MM-DD",
        "{value!r} nie jest dniem RRRR-MM-DD",
    ),
    "code_twice": Text(
        "two stations have the code {code}: {first} and {second}",
        "dwie stacje mają kod {code}: {first} i {second}",
    ),
    "no_code": Text(
        "{notation!r}: no station code can be made of EA's notation; the station is "
        "left out",
        "{notation!r}: z notation EA nie da się utworzyć kodu stacji; stację pominięto",
    ),
    "no_columns": Text(
        "the CSV lacks the columns {columns}",
        "w CSV brakuje kolumn {columns}",
    ),
    "other_series": Text(
        "a reading of {found}, not of {asked}",
        "odczyt {found}, a nie {asked}",
    ),
    "other_period": Text(
        "a reading of {value!r}, outside {start} to the day before {end}",
        "odczyt z {value!r}, spoza okresu od {start} do dnia przed {end}",
    ),
    "no_line_end": Text(
        "the file does not end with a line break: it may be cut",
        "plik nie kończy się znakiem końca wiersza: może być ucięty",
    ),
    "bad_header": Text(
        "the header is {found!r}, not dateTime,measure,value",
        "nagłówek to {found!r}, a nie dateTime,measure,value",
    ),
    "other_day": Text(
        "a reading of {value!r}, not of {day}",
        "odczyt z {value!r}, a nie z {day}",
    ),
    "no_measure": Text(
        "{value!r} is no measure of the flood-monitoring API",
        "{value!r} nie jest serią (measure) flood-monitoring API",
    ),
    "other_file": Text(
        "{url} is no file of EA's datasets",
        "{url} nie jest plikiem zbiorów EA",
    ),
    "no_station_list": Text(
        "the raw root {root} holds no {dataset}: the station list names the files",
        "katalog surowy {root} nie zawiera {dataset}: pliki wskazuje lista stacji",
    ),
    "files_from_list": Text(
        "the files of {key} are named by the station list a raw root holds: use "
        "store check or store sync",
        "pliki {key} wskazuje lista stacji zapisana w katalogu surowym: użyj "
        "store check lub store sync",
    ),
    "station_not_listed": Text(
        "{code}: the stored station list of {key} does not name this station",
        "{code}: zapisana lista stacji {key} nie wymienia tej stacji",
    ),
}
