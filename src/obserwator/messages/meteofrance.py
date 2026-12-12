"""Messages of Météo-France's provider ``METEOFRANCE`` (ADR-052): parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_listing": Text(
        "it is no S3 listing (ListBucketResult)",
        "to nie jest lista S3 (ListBucketResult)",
    ),
    "listing_entry": Text(
        "an entry of the listing without its key, size or time",
        "pozycja listy bez klucza, rozmiaru lub czasu",
    ),
    "cut_listing": Text(
        "the listing says it is cut and names no next page",
        "lista podaje, że jest ucięta, i nie wskazuje następnej strony",
    ),
    "not_text": Text("it is no UTF-8 text", "to nie jest tekst UTF-8"),
    "cut_text": Text(
        "the text does not end with a line's end: it may be cut",
        "tekst nie kończy się końcem wiersza: może być ucięty",
    ),
    "bad_header": Text(
        "the header is not that of POSTES_MF.csv",
        "nagłówek nie jest nagłówkiem POSTES_MF.csv",
    ),
    "bad_row": Text(
        "a row of another number of fields than the header",
        "wiersz o innej liczbie pól niż nagłówek",
    ),
    "bad_number": Text(
        "{value!r} is no station number of seven or eight digits, or it repeats",
        "{value!r} nie jest siedmio- lub ośmiocyfrowym numerem stacji albo się "
        "powtarza",
    ),
    "bad_value": Text(
        "{value!r} is no number or day", "{value!r} nie jest liczbą ani dniem"
    ),
    "no_stations": Text(
        "the list names no station", "lista nie wymienia żadnej stacji"
    ),
    "not_gzip": Text(
        "it is no whole gzip file: {problem}",
        "to nie jest kompletny plik gzip: {problem}",
    ),
    "no_header": Text(
        "the text does not begin with the header NUM_POSTE;…",
        "tekst nie zaczyna się nagłówkiem NUM_POSTE;…",
    ),
    "other_file": Text(
        "{url} is no file of Météo-France's datasets",
        "{url} nie jest plikiem zbiorów Météo-France",
    ),
    "files_from_listing": Text(
        "The files of {key} are named by the bucket's listing of its folder: store "
        "check and store sync name them",
        "Pliki {key} są wskazywane przez listę folderu w zasobniku: wskazują je store "
        "check i store sync",
    ),
}
