"""Messages of ``use_records.py``: a server's records of use (licence 2.6, ADR-047)."""

from obserwator.messages import Text

MESSAGES = {
    "in_root": Text(
        "The server keeps its records of use in {path}, which overlaps the root "
        "{root}: it counts in memory only and writes no file. Set another data_dir.",
        "Serwer prowadzi zapisy użycia danych w {path}, który pokrywa się z "
        "katalogiem {root}: liczy tylko w pamięci i nie zapisuje pliku. Ustaw inny "
        "data_dir.",
    ),
    "write_failed": Text(
        "Cannot write the records of use {path}: {reason}; the counts stay in memory "
        "until the next attempt",
        "Nie można zapisać zapisów użycia danych {path}: {reason}; liczby zostają w "
        "pamięci do następnej próby",
    ),
}
