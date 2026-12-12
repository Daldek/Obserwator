"""Messages of RMI's provider ``RMI`` (ADR-054): its parsers and adapter."""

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
    "cut": Text(
        "the query matched {matched!r} features, the answer says it holds {returned!r} "
        "and holds {count} (at most {limit} asked): it may be cut",
        "zapytaniu odpowiada {matched!r} obiektów, odpowiedź podaje {returned!r} i "
        "zawiera {count} (zażądano najwyżej {limit}): może być ucięta",
    ),
    "no_properties": Text(
        "a feature without its properties",
        "obiekt bez właściwości (properties)",
    ),
    "bad_list": Text(
        "a feature {value!r} of neither aws:aws_station nor synop:synop_station",
        "obiekt {value!r} spoza aws:aws_station i synop:synop_station",
    ),
    "bad_code": Text(
        "a station without its code of 4 to 8 digits ({value!r})",
        "stacja bez kodu z 4–8 cyfr ({value!r})",
    ),
    "no_stations": Text(
        "the list names no station",
        "lista nie wymienia żadnej stacji",
    ),
    "mixed_lists": Text(
        "the list mixes the stations of aws and of synop",
        "lista łączy stacje aws i synop",
    ),
    "bad_time": Text(
        "{value!r} is no ISO 8601 time",
        "{value!r} nie jest czasem ISO 8601",
    ),
    "bad_flags": Text(
        "qc_flags {value!r} is no JSON text of validated flags",
        "qc_flags {value!r} nie jest tekstem JSON flag walidacji (validated)",
    ),
    "other_station": Text(
        "a row of the station {found!r}, not of {asked}",
        "wiersz stacji {found!r}, a nie {asked}",
    ),
    "other_year": Text(
        "a row of {value!r}, outside the year {year}",
        "wiersz z {value!r}, spoza roku {year}",
    ),
    "query_refused": Text(
        "RMI refused the query {url}: {problem}",
        "RMI odrzucił zapytanie {url}: {problem}",
    ),
    "other_file": Text(
        "{url} is no file of RMI's datasets",
        "{url} nie jest plikiem zbiorów RMI",
    ),
    "other_list": Text(
        "{url} answered the station list of {found}, not of {asked}",
        "{url} zwrócił listę stacji {found}, a nie {asked}",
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
