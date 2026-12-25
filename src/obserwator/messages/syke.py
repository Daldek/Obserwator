"""Messages of Syke's provider ``SYKE`` (ADR-048): its parsers and adapter."""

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
    "not_page": Text(
        "it is no page of the table {table} (odata.metadata, value)",
        "to nie jest strona tabeli {table} (odata.metadata, value)",
    ),
    "row_not_object": Text(
        "a row of the page is no JSON object",
        "wiersz strony nie jest obiektem JSON",
    ),
    "answer_not_ok": Text(
        "the stored answer has the status {status}, not 200",
        "zapisana odpowiedź ma status {status}, nie 200",
    ),
    "site_without_ids": Text(
        "a site without its Paikka_Id, Suure_Id or Nro ([0-9A-Z]{{1,10}})",
        "stanowisko bez Paikka_Id, Suure_Id lub Nro ([0-9A-Z]{{1,10}})",
    ),
    "row_without_paikka": Text(
        "a row without its Paikka_Id",
        "wiersz bez Paikka_Id",
    ),
    "year_paged": Text(
        "a year's answer names a next page (odata.nextLink): a year is one page",
        "odpowiedź roku wskazuje następną stronę (odata.nextLink): rok to jedna strona",
    ),
    "row_of_other_year": Text(
        "a row without a day (Aika) of {year}",
        "wiersz bez dnia (Aika) roku {year}",
    ),
    "no_sites": Text(
        "The raw root {root} holds no table of the sites of {dataset}: Paikka and "
        "Havainnointi name the sites and their years",
        "Surowy magazyn {root} nie ma tabel stanowisk {dataset}: Paikka i "
        "Havainnointi wskazują stanowiska i ich lata",
    ),
    "files_from_sites": Text(
        "The files of {key} are named by the tables of the sites a raw root holds: "
        "store sync of a raw root give them",
        "Pliki zbioru {key} wskazują tabele stanowisk zapisane w surowym magazynie: "
        "podają je store sync surowego magazynu",
    ),
    "station_not_listed": Text(
        "{code}: no site of the stored table Paikka of {key}'s quantity has the number",
        "{code}: żadne stanowisko zapisanej tabeli Paikka wielkości zbioru {key} nie "
        "ma tego numeru",
    ),
    "next_page_elsewhere": Text(
        "{url}: the next page ({following}) is not of the same table",
        "{url}: następna strona ({following}) nie jest stroną tej samej tabeli",
    ),
    "too_many_pages": Text(
        "{url}: the table has more than {pages} pages",
        "{url}: tabela ma więcej niż {pages} stron",
    ),
    "not_number": Text(
        "the value {value!r} is no number", "wartość {value!r} nie jest liczbą"
    ),
    "other_file": Text(
        "{url} is no file of Syke's tables or years",
        "{url} nie jest plikiem tabel ani lat Syke",
    ),
    "query_refused": Text(
        "Syke refused the query {url}: {problem}",
        "Syke odrzucił zapytanie {url}: {problem}",
    ),
    "unknown_flag": Text(
        "the flag Lippu_id {flag} is not in the stored table Lippu (store sync "
        "fi.syke.sites stores its current version)",
        "flagi Lippu_id {flag} nie ma w zapisanej tabeli Lippu (store sync "
        "fi.syke.sites zapisuje jej bieżącą wersję)",
    ),
    "no_series_tables": Text(
        "{key} reads the tables Paikka and Lippu of fi.syke.sites, which the raw root "
        "does not hold: store sync fi.syke.sites stores them",
        "{key} czyta tabele Paikka i Lippu zbioru fi.syke.sites, których surowy "
        "magazyn nie ma: zapisuje je store sync fi.syke.sites",
    ),
    "other_site": Text(
        "{file} is no file of a site of the stored table Paikka: no site {nro} of "
        "{table} has the Paikka_Id {paikka}",
        "{file} nie jest plikiem stanowiska zapisanej tabeli Paikka: żadne stanowisko "
        "{nro} tabeli {table} nie ma Paikka_Id {paikka}",
    ),
}
