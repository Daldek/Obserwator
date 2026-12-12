"""Messages of LVĢMC's provider ``LVGMC`` (ADR-049): its parsers and adapter."""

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
    "not_text": Text(
        "it is no UTF-8 text: {problem}",
        "to nie jest tekst UTF-8: {problem}",
    ),
    "not_csv": Text("it is no CSV: {problem}", "to nie jest CSV: {problem}"),
    "no_station_columns": Text(
        "no column {columns}: no list of LVĢMC's stations",
        "brak kolumny {columns}: to nie jest lista stacji LVĢMC",
    ),
    "no_parameter_columns": Text(
        "no column {columns}: no list of LVĢMC's parameters",
        "brak kolumny {columns}: to nie jest lista parametrów LVĢMC",
    ),
    "not_hydro_list": Text(
        "a list with the column WMO_ID: no list of LVĢMC's hydrological stations",
        "lista z kolumną WMO_ID: to nie jest lista stacji hydrologicznych LVĢMC",
    ),
    "not_meteo_list": Text(
        "a list without the column WMO_ID: no list of LVĢMC's meteorological stations",
        "lista bez kolumny WMO_ID: to nie jest lista stacji meteorologicznych LVĢMC",
    ),
    "bad_row": Text(
        "the row has another number of fields than the header",
        "wiersz ma inną liczbę pól niż nagłówek",
    ),
    "bad_code": Text(
        "{code} is no identifier of an LVĢMC station (a capital letter, then 3 to 7 "
        "capital letters or digits)",
        "{code} nie jest identyfikatorem stacji LVĢMC (wielka litera, po niej od 3 do 7 "
        "wielkich liter lub cyfr)",
    ),
    "bad_value": Text(
        'the value "{value}" of {column} is not of its form',
        "wartość „{value}” kolumny {column} nie ma swojej postaci",
    ),
    "no_stations": Text(
        "the list names no station",
        "lista nie wymienia żadnej stacji",
    ),
    "no_parameters": Text(
        "the list names no parameter",
        "lista nie wymienia żadnego parametru",
    ),
    "listed_twice": Text(
        "the list names these twice: {codes}",
        "lista wymienia dwukrotnie: {codes}",
    ),
    "not_json": Text("it is no JSON: {problem}", "to nie jest JSON: {problem}"),
    "not_object": Text("it is no JSON object", "to nie jest obiekt JSON"),
    "not_success": Text(
        "CKAN's answer is no success: {error}",
        "odpowiedź CKAN nie jest sukcesem: {error}",
    ),
    "truncated": Text(
        "CKAN cut the answer at its first {rows} rows (records_truncated): no whole "
        "month",
        "CKAN obciął odpowiedź do pierwszych {rows} wierszy (records_truncated): to nie "
        "jest cały miesiąc",
    ),
    "other_query": Text(
        "the answer is of another query than the one asked: {sql}",
        "odpowiedź dotyczy innego zapytania niż zadane: {sql}",
    ),
    "other_fields": Text(
        "the answer's columns are {fields}, not STATION_ID, ABBREVIATION, DATETIME, "
        "VALUE",
        "kolumny odpowiedzi to {fields}, a nie STATION_ID, ABBREVIATION, DATETIME, "
        "VALUE",
    ),
    "no_records": Text(
        "the answer has no list of records",
        "odpowiedź nie ma listy rekordów",
    ),
    "record_not_object": Text(
        "a record is no JSON object",
        "rekord nie jest obiektem JSON",
    ),
    "other_station": Text(
        "a record is of the station {found}, not of {station} asked",
        "rekord dotyczy stacji {found}, a nie zapytanej {station}",
    ),
    "bad_record": Text(
        "a record's code, hour or value is not of its form",
        "kod, godzina lub wartość rekordu nie ma swojej postaci",
    ),
    "hour_of_other_month": Text(
        "the hour labelled {moment} does not begin in the month {month} asked",
        "godzina oznaczona {moment} nie zaczyna się w zapytanym miesiącu {month}",
    ),
    "given_twice": Text(
        "{code} of the hour labelled {moment} is given twice",
        "{code} godziny oznaczonej {moment} występuje dwukrotnie",
    ),
    "no_list": Text(
        "The raw root {root} holds no station list of {dataset}: it names the stations "
        "and so the month files",
        "Surowy magazyn {root} nie ma listy stacji {dataset}: wskazuje ona stacje, a "
        "przez to pliki miesięczne",
    ),
    "files_from_list": Text(
        "The files of {key} are named by the station list a raw root holds and by the "
        "archive's window of 365 days: store check and store sync of a raw root give "
        "them",
        "Pliki zbioru {key} wskazują lista stacji zapisana w surowym magazynie i okno "
        "archiwum z 365 dni: podają je store check i store sync surowego magazynu",
    ),
    "station_not_listed": Text(
        "{code}: no station of the stored list of {key}",
        "{code}: to nie jest stacja zapisanej listy zbioru {key}",
    ),
    "station_ended": Text(
        "{code}: the station operated from {begin} to {end}, outside the archive's "
        "window ({first} to {last}) of {key}",
        "{code}: stacja działała od {begin} do {end}, poza oknem archiwum ({first} do "
        "{last}) zbioru {key}",
    ),
    "station_not_begun": Text(
        "{code}: the station operates from {begin}, after the archive's window "
        "({first} to {last}) of {key}",
        "{code}: stacja działa od {begin}, po oknie archiwum ({first} do {last}) "
        "zbioru {key}",
    ),
    "other_file": Text(
        "{url} is no file of LVĢMC's station lists, parameter lists or month files",
        "{url} nie jest plikiem list stacji, list parametrów ani plików miesięcznych "
        "LVĢMC",
    ),
    "no_catalog": Text(
        "{provider} has no station catalog yet: its station lists and month files are "
        "stored (store sync), a catalog of its stations is not built",
        "{provider} nie ma jeszcze katalogu stacji: jego listy stacji i pliki "
        "miesięczne są zapisywane (store sync), katalog jego stacji nie jest budowany",
    ),
}
