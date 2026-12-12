"""Messages of KNMI's provider ``KNMI`` (ADR-052): its parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_text": Text("it is no UTF-8 text", "to nie jest tekst UTF-8"),
    "no_files": Text(
        "the page links no station file of the directory",
        "strona nie zawiera odnośników do plików stacji tego katalogu",
    ),
    "bad_row": Text(
        "a row of the station table links {value!r}, no daily file of its station, "
        "or repeats a station",
        "wiersz tabeli stacji wskazuje {value!r}, a nie plik dobowy swojej stacji, "
        "lub powtarza stację",
    ),
    "bad_day": Text(
        "{value!r} is no day YYYYMMDD", "{value!r} nie jest dniem RRRRMMDD"
    ),
    "unread_rows": Text(
        "the page links daily files no row of its station table reads: {names}",
        "strona wskazuje pliki dobowe, których nie odczytano z tabeli stacji: {names}",
    ),
    "no_positions": Text(
        "the answer has no station table (STN, LON, LAT, ALT, NAME)",
        "odpowiedź nie zawiera tabeli stacji (STN, LON, LAT, ALT, NAME)",
    ),
    "repeated": Text("the station {value} repeats", "stacja {value} się powtarza"),
    "not_zip": Text(
        "it is no whole ZIP archive: {problem}",
        "to nie jest kompletne archiwum ZIP: {problem}",
    ),
    "other_members": Text(
        "the ZIP holds {members}, not the one text file its name says",
        "ZIP zawiera {members}, a nie jeden plik tekstowy wskazany nazwą",
    ),
    "no_source": Text(
        "the text does not begin with KNMI's source line",
        "tekst nie zaczyna się od wiersza źródła KNMI",
    ),
    "other_station": Text(
        "the text has no column header followed by rows of the station {stn}",
        "tekst nie ma nagłówka kolumn, po którym następują wiersze stacji {stn}",
    ),
    "other_file": Text(
        "{url} is no file of KNMI's datasets",
        "{url} nie jest plikiem zbiorów KNMI",
    ),
    "files_from_pages": Text(
        "The files of {key} are named by the links of KNMI's pages: store check and "
        "store sync name them",
        "Pliki {key} są wskazywane przez odnośniki stron KNMI: wskazują je store check "
        "i store sync",
    ),
}
