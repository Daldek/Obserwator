"""Messages of DMI's provider ``DMI`` (ADR-050): its parsers and adapter."""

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
    "not_collection": Text(
        "it is no GeoJSON feature collection",
        "to nie jest kolekcja obiektów GeoJSON",
    ),
    "no_service": Text(
        "its self link names neither metObs nor oceanObs",
        "jej łącze self nie wskazuje ani metObs, ani oceanObs",
    ),
    "cut": Text(
        "the answer holds {limit} features, the most asked: it may be cut",
        "odpowiedź zawiera {limit} obiektów, tyle, ile zażądano: może być ucięta",
    ),
    "no_properties": Text(
        "a feature without its properties",
        "obiekt bez właściwości (properties)",
    ),
    "bad_station_id": Text(
        "a station without its stationId of 5 to 7 digits ({value!r})",
        "stacja bez stationId z 5–7 cyfr ({value!r})",
    ),
    "no_stations": Text(
        "the collection names no station",
        "kolekcja nie wymienia żadnej stacji",
    ),
    "bad_time": Text(
        "{value!r} is no ISO 8601 time",
        "{value!r} nie jest czasem ISO 8601",
    ),
    "other_series": Text(
        "an observation of {found}, not of {asked}",
        "obserwacja {found}, a nie {asked}",
    ),
    "other_year": Text(
        "an observation of {value}, outside the year {year}",
        "obserwacja z {value}, spoza roku {year}",
    ),
    "bad_value": Text(
        "a value that is no number ({value!r})",
        "wartość, która nie jest liczbą ({value!r})",
    ),
    "query_refused": Text(
        "DMI refused the query {url}: {problem}",
        "DMI odrzucił zapytanie {url}: {problem}",
    ),
    "other_file": Text(
        "{url} is no file of DMI's datasets",
        "{url} nie jest plikiem zbiorów DMI",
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
