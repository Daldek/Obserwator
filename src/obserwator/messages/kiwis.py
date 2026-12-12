"""Messages of the providers on KISTERS KiWIS (ADR-051): their parsers and adapter."""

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
    "refused": Text(
        "KiWIS answered an error: {problem}",
        "KiWIS odpowiedział błędem: {problem}",
    ),
    "not_table": Text(
        "it is no KiWIS table (a first row of column names)",
        "to nie jest tabela KiWIS (pierwszy wiersz z nazwami kolumn)",
    ),
    "no_column": Text(
        "the columns {columns} are missing",
        "brak kolumn {columns}",
    ),
    "bad_row": Text(
        "a row that is not as long as the header",
        "wiersz innej długości niż nagłówek",
    ),
    "no_rows": Text(
        "the table names nothing",
        "tabela niczego nie wymienia",
    ),
    "bad_time": Text(
        "{value!r} is no ISO 8601 time with an offset",
        "{value!r} nie jest czasem ISO 8601 z przesunięciem strefy",
    ),
    "bad_station_no": Text(
        "a station without its number of the service's form, or one repeated "
        "({value!r})",
        "stacja bez numeru w postaci usługi lub powtórzona ({value!r})",
    ),
    "bad_ts_id": Text(
        "a series without its numeric id, or one repeated ({value!r})",
        "szereg bez liczbowego identyfikatora lub powtórzony ({value!r})",
    ),
    "not_one_series": Text(
        "it is not the values of one series",
        "to nie są wartości jednego szeregu",
    ),
    "other_series": Text(
        "the values of {found}, not of {asked}",
        "wartości {found}, a nie {asked}",
    ),
    "rows_differ": Text(
        "the answer counts {rows!r} rows and holds {count}: it may be cut",
        "odpowiedź podaje {rows!r} wierszy, a zawiera {count}: może być ucięta",
    ),
    "cut": Text(
        "the answer holds {limit} values, the service's limit: it may be cut",
        "odpowiedź zawiera {limit} wartości, limit usługi: może być ucięta",
    ),
    "other_year": Text(
        "a value of {value!r}, outside the year {year}",
        "wartość z {value!r}, spoza roku {year}",
    ),
    "not_ordered": Text(
        "a value of {value!r} not after the one before",
        "wartość z {value!r} nie jest późniejsza od poprzedniej",
    ),
    "bad_value": Text(
        "a value that is no number ({value!r})",
        "wartość, która nie jest liczbą ({value!r})",
    ),
    "bad_code": Text(
        "a quality code that is no whole number ({value!r})",
        "kod jakości, który nie jest liczbą całkowitą ({value!r})",
    ),
    "bad_change": Text(
        "a changed interval without its bounds in order ({start!r} to {end!r})",
        "zmieniony przedział bez uporządkowanych granic ({start!r} do {end!r})",
    ),
    "query_refused": Text(
        "{provider} refused the request {url}: {problem}",
        "{provider} odrzucił zapytanie {url}: {problem}",
    ),
    "other_file": Text(
        "{url} is no file of {provider}'s datasets",
        "{url} nie jest plikiem zbiorów {provider}",
    ),
    "no_station_list": Text(
        "the raw root {root} holds no {dataset}: its series list names the files",
        "katalog surowy {root} nie zawiera {dataset}: pliki wskazuje jego lista "
        "szeregów",
    ),
    "files_from_list": Text(
        "the files of {key} are named by the series list a raw root holds: use "
        "store check or store sync",
        "pliki {key} wskazuje lista szeregów zapisana w katalogu surowym: użyj "
        "store check lub store sync",
    ),
    "station_not_listed": Text(
        "{code}: the stored series list of {key} names no series of this station",
        "{code}: zapisana lista szeregów {key} nie wymienia szeregu tej stacji",
    ),
}
