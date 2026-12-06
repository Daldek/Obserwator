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
        "{provider} has no current data of the kind {kind}; its kinds: {kinds}",
        "{provider} nie ma danych bieżących rodzaju {kind}; jego rodzaje: {kinds}",
    ),
    "station_not_of_provider": Text(
        "{station} is no station code of {provider} (its codes match {pattern})",
        "{station} nie jest kodem stacji {provider} (jego kody pasują do {pattern})",
    ),
    "station_required": Text(
        "The current {kind} data of {provider} are read station by station: name one "
        "station",
        "Dane bieżące rodzaju {kind} dostawcy {provider} czyta się stacja po stacji: "
        "podaj jedną stację",
    ),
    "variable_not_served": Text(
        "{variable} is no current {kind} variable of {provider}; its variables: "
        "{variables}",
        "{variable} nie jest bieżącą zmienną rodzaju {kind} dostawcy {provider}; jego "
        "zmienne: {variables}",
    ),
    "no_variables": Text(
        "Give at least one variable, or none for all of them",
        "Podaj co najmniej jedną zmienną albo żadnej, aby czytać wszystkie",
    ),
    "unreadable_answer": Text(
        "The answer of {url} cannot be read as current data: {reason}",
        "Odpowiedzi {url} nie da się odczytać jako danych bieżących: {reason}",
    ),
    "no_objects": Text("no list of stations", "brak listy stacji"),
    "no_table": Text("no table of values", "brak tabeli wartości"),
    "no_rows": Text("no rows of a page", "brak wierszy strony"),
}
