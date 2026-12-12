"""Messages of LGT's provider ``LGT`` (ADR-049): its parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_gzip": Text(
        "the stored file is no gzip-compressed export: {problem}",
        "zapisany plik nie jest skompresowanym gzip eksportem: {problem}",
    ),
    "not_text": Text(
        "it is no UTF-8 text: {problem}",
        "to nie jest tekst UTF-8: {problem}",
    ),
    "not_csv": Text("it is no CSV: {problem}", "to nie jest CSV: {problem}"),
    "no_columns": Text(
        "no column {columns}: no export of LGT's groundwater level measurements",
        "brak kolumny {columns}: to nie jest eksport pomiarów poziomu wód podziemnych "
        "LGT",
    ),
    "bad_row": Text(
        "the row has another number of fields than the header",
        "wiersz ma inną liczbę pól niż nagłówek",
    ),
    "bad_value": Text(
        'the value "{value}" is not of its column\'s form',
        "wartość „{value}” nie ma postaci swojej kolumny",
    ),
    "point_changed": Text(
        "point {point} has another {column} than in its rows before",
        "punkt {point} ma inną wartość {column} niż w swoich wcześniejszych wierszach",
    ),
    "given_twice": Text(
        "point {point} gives the day {day} twice with other values",
        "punkt {point} podaje dzień {day} dwukrotnie z innymi wartościami",
    ),
    "no_rows": Text(
        "it gives no measurement",
        "nie podaje żadnego pomiaru",
    ),
    "no_files": Text(
        "{key} has no files of its own: its series is built from the export of "
        "lt.lgt.groundwater_levels, which store sync keeps",
        "{key} nie ma własnych plików: jego seria powstaje z eksportu "
        "lt.lgt.groundwater_levels, który zapisuje store sync",
    ),
    "other_file": Text(
        "{url} is no file of LGT's export",
        "{url} nie jest plikiem eksportu LGT",
    ),
    "no_catalog": Text(
        "{provider} has no station catalog yet: its export is stored (store sync), a "
        "catalog of its points is not built",
        "{provider} nie ma jeszcze katalogu stacji: jego eksport jest zapisywany "
        "(store sync), katalog jego punktów nie jest budowany",
    ),
}
