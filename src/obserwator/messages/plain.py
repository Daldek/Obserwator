"""Messages of ``store/plain.py``: the targets of a plain plan (DEV-19.10)."""

from obserwator.messages import Text

MESSAGES = {
    "write": Text(
        "Write {what} to {target}",
        "Zapis {what} do {target}",
    ),
    "replace": Text(
        "Write {what} to {target}, replacing the existing file",
        "Zapis {what} do {target}, istniejący plik zostanie zastąpiony",
    ),
    "output_exists": Text(
        "{target} exists, so {what} is not written; --force replaces it",
        "{target} istnieje, więc nie zostanie nadpisany (dotyczy: {what}); --force go "
        "zastąpi",
    ),
    "duplicate_output_name": Text(
        "{target} is the target of more than one file of this request ({what})",
        "{target} jest celem więcej niż jednego pliku tego żądania ({what})",
    ),
    "output_in_store": Text(
        "{target} is, or lies in, a store, so {what} is not written; --root writes "
        "the store",
        "{target} jest magazynem albo leży w magazynie, więc nie zostanie zapisany "
        "(dotyczy: {what}); --root zapisuje magazyn",
    ),
    "output_file_in_store": Text(
        "{target} lies in a store, so {what} is not written; an export goes outside "
        "every store",
        "{target} leży w magazynie, więc nie zostanie zapisany (dotyczy: {what}); "
        "eksport zapisuje się poza każdym magazynem",
    ),
    "provenance_what": Text(
        "the versions the CSV comes from (beside the entries of other files)",
        "wersji, z których powstał plik CSV (obok wpisów innych plików)",
    ),
    "attribution_what": Text(
        "the attribution lines and terms notice of the providers' data (merged with "
        "the lines the file holds)",
        "linii atrybucji i informacji o warunkach danych dostawców (scalonych z "
        "liniami, które plik już zawiera)",
    ),
}
