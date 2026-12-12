"""Messages of MeteoLux's provider ``METEOLUX`` (ADR-052): its parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_json": Text("it is no JSON", "to nie jest JSON"),
    "no_data": Text(
        "it holds no list of stations (data)",
        "nie zawiera listy stacji (data)",
    ),
    "cut": Text(
        "the answer counts {total} stations and holds {rows}: it may be a page",
        "odpowiedź podaje {total} stacji, a zawiera {rows}: może być stroną",
    ),
    "bad_station": Text(
        "a station without its WMO index of five digits, or one repeated ({value!r})",
        "stacja bez pięciocyfrowego indeksu WMO lub powtórzona ({value!r})",
    ),
    "no_stations": Text("the answer names no station", "odpowiedź nie wymienia stacji"),
    "no_header": Text(
        "the file does not begin with its header DATE,DXT (…",
        "plik nie zaczyna się nagłówkiem DATE,DXT (…",
    ),
    "cut_text": Text(
        "the file does not end with a line's end: it may be cut",
        "plik nie kończy się końcem wiersza: może być ucięty",
    ),
    "bad_row": Text(
        "a row that is not a day DD.MM.YYYY and four values",
        "wiersz, który nie jest dniem DD.MM.RRRR i czterema wartościami",
    ),
    "gap": Text(
        "the day {day} where {expected} was expected",
        "dzień {day} w miejscu oczekiwanego {expected}",
    ),
    "other_file": Text(
        "{url} is no file of MeteoLux's datasets",
        "{url} nie jest plikiem zbiorów MeteoLux",
    ),
    "one_file": Text(
        "The dataset {key} is one file of Findel's whole record: the option {option} "
        "does not apply",
        "Zbiór {key} to jeden plik z całym okresem Findel: opcja {option} nie ma "
        "zastosowania",
    ),
}
