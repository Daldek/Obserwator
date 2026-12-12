"""Messages of Keskkonnaagentuur's provider ``KAUR`` (ADR-049): its parsers and adapter."""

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
    "not_rows": Text(
        "it is no JSON array of rows (objects)",
        "to nie jest tablica JSON wierszy (obiektów)",
    ),
    "bad_field": Text(
        "a row without a valid {field}",
        "wiersz bez poprawnego pola {field}",
    ),
    "no_stations": Text(
        "the list names no station",
        "lista nie wymienia żadnej stacji",
    ),
    "other_station": Text(
        "the row is of the station {found}, not of the station {asked} asked",
        "wiersz dotyczy stacji {found}, a nie zapytanej stacji {asked}",
    ),
    "other_year": Text(
        "the row is of another year than {year}",
        "wiersz dotyczy innego roku niż {year}",
    ),
    "other_element": Text(
        "the row's element {element} is none of {expected}",
        "element wiersza {element} nie jest żadnym z {expected}",
    ),
    "bad_day": Text(
        "the row names no day (kuu, paev)",
        "wiersz nie wskazuje dnia (kuu, paev)",
    ),
    "conflicting": Text(
        "{label}: {count} values Keskkonnaagentuur gives in rows that disagree (no "
        "later publication settles them) are missing: {items}",
        "{label}: {count} wartości, które Keskkonnaagentuur podaje w niezgodnych "
        "wierszach (żadna późniejsza publikacja ich nie rozstrzyga), to braki danych: "
        "{items}",
    ),
    "other_hour": Text(
        "a time is no full hour of {year}-{month} (timeline_ts_utc)",
        "czas nie jest pełną godziną miesiąca {year}-{month} (timeline_ts_utc)",
    ),
    "query_refused": Text(
        "Keskkonnaagentuur refused the query {url}: {problem}",
        "Keskkonnaagentuur odrzucił zapytanie {url}: {problem}",
    ),
    "truncated": Text(
        "Keskkonnaagentuur's answer to {url} holds {held} of the {total} rows its "
        "query matched: its row limit cut it, so it is not kept",
        "Odpowiedź Keskkonnaagentuur na {url} zawiera {held} z {total} wierszy "
        "pasujących do zapytania: obciął ją limit wierszy, więc nie jest zapisana",
    ),
    "no_station_list": Text(
        "The raw root {root} holds no station list of {dataset}: it names the stations "
        "and their periods",
        "Surowy magazyn {root} nie ma listy stacji {dataset}: wskazuje ona stacje i "
        "ich okresy",
    ),
    "files_from_list": Text(
        "The files of {key} are named by the station list a raw root holds: store "
        "check and store sync of a raw root give them",
        "Pliki zbioru {key} wskazuje lista stacji zapisana w surowym magazynie: podają "
        "je store check i store sync surowego magazynu",
    ),
    "station_not_listed": Text(
        "{code}: the stored station list names no station of this code for {key}",
        "{code}: zapisana lista stacji nie wymienia stacji o tym kodzie dla {key}",
    ),
    "other_file": Text(
        "{url} is no file of Keskkonnaagentuur's datasets",
        "{url} nie jest plikiem zbiorów Keskkonnaagentuur",
    ),
    "no_catalog": Text(
        "Keskkonnaagentuur ({provider}) has no station catalog yet: its station lists "
        "and files are stored and its series built, the catalog comes later (ADR-049)",
        "Keskkonnaagentuur ({provider}) nie ma jeszcze katalogu stacji: jego listy "
        "stacji i pliki są zapisywane, a serie budowane, katalog przyjdzie później "
        "(ADR-049)",
    ),
}
