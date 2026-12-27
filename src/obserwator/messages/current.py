"""Messages of ``current.py``: ``current read``, the current values of any provider (ADR-043)."""

from obserwator.messages import Text

MESSAGES = {
    "no_current_data": Text(
        "{provider} has no current data that Obserwator reads; current read reads "
        "{providers}",
        "{provider} nie ma danych bieżących, które czyta Obserwator; current read "
        "czyta {providers}",
    ),
    "kind_not_served": Text(
        "{provider} has no current data of this kind: {kind}",
        "{provider} nie ma danych bieżących tego rodzaju: {kind}",
    ),
    "kind_hydro": Text("hydrological", "hydrologiczne"),
    "kind_meteo": Text("meteorological", "meteorologiczne"),
    "kind_groundwater": Text("hydrogeological", "hydrogeologiczne"),
    "kind_sea": Text("oceanographic", "oceanograficzne"),
    "station_not_of_provider": Text(
        "{station} is no station code of {provider} (its codes match {pattern})",
        "{station} nie jest kodem stacji {provider} (jego kody pasują do {pattern})",
    ),
    "station_required": Text(
        "The current {kind} data of {provider} are read station by station: name one "
        "station",
        "Dane bieżące ({kind}) dostawcy {provider} czyta się stacja po stacji: "
        "podaj jedną stację",
    ),
    "variable_not_served": Text(
        "{variable} is no current {kind} variable of {provider}; its variables: "
        "{variables}",
        "{variable} nie jest bieżącą zmienną ({kind}) dostawcy {provider}; jego "
        "zmienne: {variables}",
    ),
    "no_variables": Text(
        "Give at least one variable, or none for all of them",
        "Podaj co najmniej jedną zmienną albo żadnej, aby czytać wszystkie",
    ),
    "no_values": Text(
        "The current data of {provider} hold no value of station {station}: it does not "
        "measure this now, or no station has this code (stations find looks it up)",
        "Dane bieżące {provider} nie mają wartości stacji {station}: teraz tego nie mierzy "
        "albo żadna stacja nie ma tego kodu (szuka go stations find)",
    ),
    "stations_failed": Text(
        "The current data of {provider} lack {count} station(s), whose files could not be "
        "read now: {stations}",
        "W danych bieżących {provider} brakuje stacji ({count}), których plików nie "
        "udało się teraz odczytać: {stations}",
    ),
    "station_failed": Text(
        "The file of station {station} of {provider} could not be read now",
        "Pliku stacji {station} ({provider}) nie udało się teraz odczytać",
    ),
    "unreadable_answer": Text(
        "The answer of {url} cannot be read as current data: {reason}",
        "Odpowiedzi {url} nie da się odczytać jako danych bieżących: {reason}",
    ),
    "no_objects": Text("no list of stations", "brak listy stacji"),
    "no_rows": Text("no rows of a page", "brak wierszy strony"),
}
