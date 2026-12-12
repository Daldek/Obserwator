"""Messages of SGU's provider ``SGU`` (ADR-050): its parsers and adapter."""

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
        "the answer holds {returned} features of {matched} matched (at most {limit} "
        "asked): it is cut",
        "odpowiedź zawiera {returned} obiektów z {matched} pasujących (zażądano "
        "najwyżej {limit}): jest ucięta",
    ),
    "no_properties": Text(
        "a feature without its properties",
        "obiekt bez właściwości (properties)",
    ),
    "bad_well": Text(
        "a well without its platsbeteckning, or one repeated ({value!r})",
        "studnia bez platsbeteckning lub powtórzona ({value!r})",
    ),
    "no_stations": Text(
        "the collection names no well",
        "kolekcja nie wymienia żadnej studni",
    ),
    "bad_time": Text(
        "{value!r} is no ISO 8601 time",
        "{value!r} nie jest czasem ISO 8601",
    ),
    "other_well": Text(
        "a row of the well {found!r}, not of {asked}",
        "wiersz studni {found!r}, a nie {asked}",
    ),
    "bad_value": Text(
        "a level that is no number ({value!r})",
        "poziom, który nie jest liczbą ({value!r})",
    ),
    "other_file": Text(
        "{url} is no file of SGU's datasets",
        "{url} nie jest plikiem zbiorów SGU",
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
        "{code}: the stored station list of {key} does not name this well",
        "{code}: zapisana lista stacji {key} nie wymienia tej studni",
    ),
}
