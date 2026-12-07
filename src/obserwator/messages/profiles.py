"""Messages of ``store/profiles.py``: the profiles of a platform (ADR-047)."""

from obserwator.messages import Text

MESSAGES = {
    "not_profile_dataset": Text(
        "{dataset} holds no profiles; the profile datasets: {allowed}",
        "{dataset} nie zawiera profili; zbiory profili: {allowed}",
    ),
    "month_without_profile": Text(
        "The inputs of {key} hold no profile of {month}",
        "Dane wejściowe {key} nie mają profilu z {month}",
    ),
    "version_collision": Text(
        "No free directory for a version of the profiles in {parent}",
        "Brak wolnego katalogu dla wersji profili w {parent}",
    ),
    "end_before_start": Text(
        "end is before start", "koniec (end) jest przed początkiem (start)"
    ),
    "checksum": Text(
        "The file {file} does not match the checksum of its profiles' index",
        "Plik {file} nie zgadza się z sumą kontrolną indeksu profili",
    ),
    "no_profile": Text(
        "The data root holds no profile of {station} in {dataset} for the days asked",
        "Magazyn danych nie ma profilu {station} w {dataset} z podanych dni",
    ),
    "unknown_variables": Text(
        "Variables {variables} are not variables of {dataset}; its variables: "
        "{allowed}",
        "Zmienne {variables} nie są zmiennymi {dataset}; jego zmienne: {allowed}",
    ),
    "not_a_day": Text(
        "{option} {value} is no ISO date (YYYY-MM-DD)",
        "{option} {value} nie jest datą ISO (RRRR-MM-DD)",
    ),
}
