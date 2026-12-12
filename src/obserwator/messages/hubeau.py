"""Messages of Hub'Eau's provider ``HUBEAU`` (ADR-054): its parsers and adapter."""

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
    "no_records": Text(
        "it is no Hub'Eau answer with a list of records (data)",
        "to nie jest odpowiedź Hub'Eau z listą rekordów (data)",
    ),
    "cut": Text(
        "the answer may be cut: it counts {count} records, holds {records}, names a "
        "next page or reaches the page size {limit}",
        "odpowiedź może być ucięta: liczy {count} rekordów, zawiera {records}, "
        "wskazuje następną stronę lub osiąga rozmiar strony {limit}",
    ),
    "bad_time": Text(
        "{value!r} is no ISO 8601 date or time",
        "{value!r} nie jest datą ani czasem ISO 8601",
    ),
    "bad_code": Text(
        "a station without its code of 10 characters ({value!r})",
        "stacja bez kodu z 10 znaków ({value!r})",
    ),
    "bad_borehole": Text(
        "a borehole without its BSS code (bss_id) of the form BSS000AAAA ({value!r})",
        "otwór bez kodu BSS (bss_id) w postaci BSS000AAAA ({value!r})",
    ),
    "repeated_code": Text(
        "the station {value} is listed twice",
        "stacja {value} występuje dwukrotnie",
    ),
    "no_stations": Text(
        "the list names no station",
        "lista nie wymienia żadnej stacji",
    ),
    "other_station": Text(
        "a value of the station {found}, not of {asked}",
        "wartość stacji {found}, a nie {asked}",
    ),
    "other_year": Text(
        "a value of {value}, outside the year {year}",
        "wartość z {value}, spoza roku {year}",
    ),
    "no_quantity": Text(
        "a value without its quantity (grandeur_hydro_elab)",
        "wartość bez wielkości (grandeur_hydro_elab)",
    ),
    "bad_value": Text(
        "a value that is no number ({value!r})",
        "wartość, która nie jest liczbą ({value!r})",
    ),
    "bad_status": Text(
        "a value without its status code ({value!r})",
        "wartość bez kodu statusu ({value!r})",
    ),
    "bad_change": Text(
        "a value of the change scan without its station or day",
        "wartość przeglądu zmian bez stacji lub dnia",
    ),
    "scan_cut": Text(
        "the change scan {url} is incomplete: its pages do not hold the {count} values "
        "it counts",
        "przegląd zmian {url} jest niepełny: jego strony nie zawierają {count} "
        "wartości, które liczy",
    ),
    "query_refused": Text(
        "Hub'Eau refused the query {url}: {problem}",
        "Hub'Eau odrzucił zapytanie {url}: {problem}",
    ),
    "other_file": Text(
        "{url} is no file of Hub'Eau's datasets",
        "{url} nie jest plikiem zbiorów Hub'Eau",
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
