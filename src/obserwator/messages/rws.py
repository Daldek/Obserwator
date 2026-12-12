"""Messages of Rijkswaterstaat's provider ``RWS`` (ADR-055): its parsers and adapter."""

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
    "not_object": Text("it is no JSON object", "to nie jest obiekt JSON"),
    "not_successful": Text(
        "RWS says the request failed: {problem}",
        "RWS podaje, że zapytanie się nie powiodło: {problem}",
    ),
    "no_list": Text(
        "a list RWS's answer holds is missing or no list",
        "brak listy odpowiedzi RWS lub nie jest ona listą",
    ),
    "no_id": Text(
        "an entry without its message id or code",
        "wpis bez identyfikatora komunikatu lub kodu",
    ),
    "unknown_link": Text(
        "a link names a location or metadata the catalogue does not list",
        "powiązanie wskazuje lokalizację lub metadane, których katalog nie wymienia",
    ),
    "no_locations": Text(
        "the catalogue links no location to water level or discharge",
        "katalog nie wiąże żadnej lokalizacji ze stanem wody ani przepływem",
    ),
    "other_series": Text(
        "a series of {found!r} or of another quantity, not of {location!r}",
        "seria {found!r} lub innej wielkości, a nie {location!r}",
    ),
    "bad_count": Text(
        "a count that is no number of values of a year (or month): {value!r}",
        "liczba, która nie jest liczbą wartości roku (lub miesiąca): {value!r}",
    ),
    "other_time": Text(
        "a value at {value!r}, outside the period {start} to {end}",
        "wartość z {value!r}, spoza okresu od {start} do {end}",
    ),
    "no_status": Text(
        "a value without its measured value or its status",
        "wartość bez wartości pomiaru lub jej statusu",
    ),
    "query_refused": Text(
        "RWS refused the query of {url}: {problem}",
        "RWS odrzucił zapytanie do {url}: {problem}",
    ),
    "other_file": Text(
        "{path} is no file of RWS's datasets",
        "{path} nie jest plikiem zbiorów RWS",
    ),
    "no_catalogue": Text(
        "the raw root {root} holds no {dataset}: the catalogue names the files",
        "katalog surowy {root} nie zawiera {dataset}: pliki wskazuje katalog RWS",
    ),
    "files_from_list": Text(
        "the files of {key} are named by the catalogue and the counts a raw root "
        "holds: use store check or store sync",
        "pliki {key} wskazują katalog i liczby wartości zapisane w katalogu surowym: "
        "użyj store check lub store sync",
    ),
    "station_not_listed": Text(
        "{code}: the stored catalogue does not link this location to {key}",
        "{code}: zapisany katalog nie wiąże tej lokalizacji z {key}",
    ),
    "no_counts": Text(
        "{code}: the raw root holds no counts of this location ({dataset}): store "
        "sync it first",
        "{code}: katalog surowy nie zawiera liczb wartości tej lokalizacji ({dataset}): "
        "najpierw wykonaj dla nich store sync",
    ),
    "cut": Text(
        "{url} answered {values} values for {code} {period}, the most RWS gives one "
        "request ({cap}): the answer may be cut",
        "{url} zwrócił {values} wartości dla {code} {period}, tyle, ile RWS podaje w "
        "jednym zapytaniu ({cap}): odpowiedź może być ucięta",
    ),
    "fewer_values": Text(
        "{code} {year}: the answers hold {values} values, RWS counted {counted}: an "
        "answer may be cut",
        "{code} {year}: odpowiedzi zawierają {values} wartości, RWS naliczył "
        "{counted}: odpowiedź może być ucięta",
    ),
    "month_over_chunk": Text(
        "{code} {year}-{month:02d}: RWS counts {counted} values in the month, more than "
        "one request is asked for ({chunk}): the month is not split further",
        "{code} {year}-{month:02d}: RWS nalicza w miesiącu {counted} wartości, więcej "
        "niż jedno zapytanie ({chunk}): miesiąc nie jest dzielony dalej",
    ),
}
