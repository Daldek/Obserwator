"""Messages of the error registry and of file-system errors (``exceptions.py``)."""

from obserwator.messages import Text

MESSAGES = {
    # Titles of the registry (``ERROR_CODES``; the title of a problem document).
    "title_validation_error": Text("Invalid input", "Nieprawidłowe dane wejściowe"),
    "title_not_found": Text("Not found", "Nie znaleziono"),
    "title_no_data": Text("No data", "Brak danych"),
    "title_conflict": Text("State conflict", "Konflikt stanu"),
    "title_source_unavailable": Text(
        "Data source unavailable", "Źródło danych niedostępne"
    ),
    "title_missing_dependency": Text(
        "Missing optional dependency", "Brak opcjonalnej zależności"
    ),
    "title_data_error": Text("Invalid data", "Niepoprawne dane"),
    "title_store_unavailable": Text("Store unavailable", "Magazyn niedostępny"),
    "title_io_error": Text("File system error", "Błąd systemu plików"),
    "title_cancelled": Text("Cancelled", "Anulowano"),
    "title_forbidden": Text("Not allowed", "Operacja niedozwolona"),
    "title_unsupported": Text("Not supported", "Nieobsługiwane"),
    "title_method_not_allowed": Text("Method not allowed", "Niedozwolona metoda"),
    "title_unauthorized": Text("Authentication required", "Wymagane uwierzytelnienie"),
    "title_rate_limited": Text("Too many requests", "Zbyt wiele żądań"),
    "title_internal_error": Text("Internal error", "Błąd wewnętrzny"),
    # File-system errors (``describe_os_error``).
    "file_system": Text("File system error: {reason}", "Błąd systemu plików: {reason}"),
    "file_system_path": Text(
        "File system error: {reason}: {path}", "Błąd systemu plików: {reason}: {path}"
    ),
    "os_permission_denied": Text("permission denied", "brak uprawnień"),
    "os_not_permitted": Text("operation not permitted", "operacja niedozwolona"),
    "os_no_such_file": Text(
        "no such file or directory", "nie ma takiego pliku ani katalogu"
    ),
    "os_not_a_directory": Text(
        "a path component is not a directory", "element ścieżki nie jest katalogiem"
    ),
    "os_is_a_directory": Text("the path is a directory", "ścieżka jest katalogiem"),
    "os_file_exists": Text("the file already exists", "plik już istnieje"),
    "os_no_space": Text("no space left on the device", "brak miejsca na urządzeniu"),
    "os_read_only": Text("read-only file system", "system plików tylko do odczytu"),
    # Default text of ``ObserwatorStoreDependencyError``.
    "store_extra": Text(
        "Install the extra: {install}",
        "Zainstaluj dodatek: {install}",
    ),
    # Hints of the error document (``hint``, ``obserwator.error_report``).
    "hint_allowed": Text(
        "Use {flag} with one of: {allowed}",
        "Użyj {flag} z jedną z wartości: {allowed}",
    ),
    "hint_allowed_many": Text(
        "Use {flag} with one of the values in details.allowed",
        "Użyj {flag} z jedną z wartości z details.allowed",
    ),
    "hint_unknown_option": Text(
        "Use the options of {command} only: obserwator commands schema --command "
        "'{command}' lists them",
        "Użyj tylko opcji komendy {command}: wypisuje je obserwator commands schema "
        "--command '{command}'",
    ),
    "hint_unknown_command": Text(
        "obserwator commands list names every command",
        "obserwator commands list wypisuje wszystkie komendy",
    ),
    "hint_missing_option": Text(
        "Give {flag}; obserwator commands schema --command NAME describes it",
        "Podaj {flag}; opis daje obserwator commands schema --command NAZWA",
    ),
    "hint_wrong_type": Text(
        "Correct the value of {flag}; obserwator commands schema --command NAME gives "
        "its form",
        "Popraw wartość {flag}; jej postać podaje obserwator commands schema --command "
        "NAZWA",
    ),
    "hint_range": Text(
        "Give {flag} a value from {low} to {high}",
        "Podaj {flag} o wartości od {low} do {high}",
    ),
    "hint_minimum": Text(
        "Give {flag} a value of at least {low}",
        "Podaj {flag} o wartości co najmniej {low}",
    ),
    "hint_maximum": Text(
        "Give {flag} a value of at most {high}",
        "Podaj {flag} o wartości co najwyżej {high}",
    ),
    "hint_path_missing": Text(
        "Check the path given with {flag}", "Sprawdź ścieżkę podaną w {flag}"
    ),
    "hint_invalid_config": Text(
        "Correct the file; obserwator config show names it and its error",
        "Popraw plik; wskazuje go i jego błąd obserwator config show",
    ),
    "hint_exclusive_options": Text(
        "Give only one of {flags}",
        "Podaj tylko jedną z opcji {flags}",
    ),
    "hint_store_only_option": Text(
        "Drop {flag}, or write to the store with --root instead of --output-dir",
        "Pomiń {flag} albo zapisz do magazynu z --root zamiast --output-dir",
    ),
    "hint_not_in_store": Text(
        "Download the dataset as plain files with --output-dir",
        "Pobierz zbiór jako zwykłe pliki z --output-dir",
    ),
    "hint_output_exists": Text(
        "Add --force to replace the existing output, or choose another output path",
        "Dodaj --force, aby zastąpić istniejące wyjście, albo wybierz inną ścieżkę "
        "wyjścia",
    ),
    "hint_output_in_store": Text(
        "Choose an output path outside every store, or write to the store with "
        "--root instead of --output-dir",
        "Wybierz ścieżkę wyjścia poza każdym magazynem albo zapisz do magazynu z "
        "--root zamiast --output-dir",
    ),
    "hint_nested_store": Text(
        "Choose a --root that neither lies in another store nor holds one",
        "Wybierz --root, który nie leży w innym magazynie ani go nie zawiera",
    ),
    "hint_not_empty": Text(
        "Choose a new or empty directory as --root, or the root of an existing "
        "Obserwator store",
        "Wybierz jako --root nowy albo pusty katalog lub korzeń istniejącego "
        "magazynu Obserwatora",
    ),
    "hint_replica": Text(
        "Write to the root this copy was made from, then copy it again; delete "
        "obserwator-replica.json only where the copy is to become a root of its own",
        "Zapisuj w katalogu, z którego powstała ta kopia, i skopiuj go ponownie; "
        "obserwator-replica.json usuń tylko tam, gdzie kopia ma się stać osobnym "
        "katalogiem głównym",
    ),
    "hint_full_series": Text(
        "Build the chosen stations or years into another data root (--root), or the "
        "whole dataset here without --stations and --years",
        "Zbuduj wybrane stacje lub lata w innym katalogu danych (--root) albo tutaj "
        "cały zbiór, bez --stations i --years",
    ),
    "hint_sync_locked": Text(
        "Run store sync again once the other run has ended; store sync --check plans "
        "without the lock",
        "Uruchom store sync ponownie po zakończeniu tamtego przebiegu; store sync "
        "--check planuje bez blokady",
    ),
    "hint_day_not_closed": Text(
        "Give --start and --end up to yesterday (UTC): today's day is not over",
        "Podaj --start i --end najdalej do wczoraj (UTC): dzisiejsza doba się nie "
        "skończyła",
    ),
    "hint_harvest_reach": Text(
        "Give a --start at most 40 days before today (UTC)",
        "Podaj --start najwyżej 40 dni przed dniem dzisiejszym (UTC)",
    ),
    "hint_not_capture": Text(
        "Drop --start and --end: they choose the UTC days of capture datasets only",
        "Pomiń --start i --end: wybierają doby UTC wyłącznie zbiorów zapisów",
    ),
    "hint_no_marker": Text(
        "Run obserwator store init --root {path}: it verifies the layout and writes "
        "the marker",
        "Uruchom obserwator store init --root {path}: sprawdzi układ i zapisze "
        "znacznik",
    ),
    "hint_missing_store": Text(
        "Create the store with obserwator store init --root {path}, or give --root of "
        "an existing store",
        "Utwórz magazyn: obserwator store init --root {path}, albo podaj --root "
        "istniejącego magazynu",
    ),
    "hint_no_marker_data": Text(
        "Run obserwator store init --kind data --root {path}: it verifies the layout "
        "and writes the marker",
        "Uruchom obserwator store init --kind data --root {path}: sprawdzi układ i "
        "zapisze znacznik",
    ),
    "hint_no_raw_root": Text(
        "Give a raw root: obserwator store sync and datasets download fill it with "
        "--root. Plain files of --output-dir are no store, and no series is built from "
        "them",
        "Podaj katalog surowy: wypełniają go obserwator store sync i datasets download "
        "z --root. Zwykłe pliki z --output-dir nie są magazynem i nie zbuduje się z "
        "nich szeregu",
    ),
    "hint_missing_raw_root": Text(
        "Fill the raw root with obserwator store sync --root {path} (obserwator store "
        "init --root {path} creates it empty), or give the --root (--raw-root of a "
        "build) of an existing raw root",
        "Wypełnij katalog surowy: obserwator store sync --root {path} (pusty tworzy "
        "obserwator store init --root {path}) albo podaj --root (--raw-root budowania) "
        "istniejącego katalogu surowego",
    ),
    "hint_missing_data_root": Text(
        "Create the data root with obserwator store init --kind data --root {path} "
        "(series build and stations build create it too), or give --root of an "
        "existing data root",
        "Utwórz katalog danych: obserwator store init --kind data --root {path} "
        "(tworzą go też series build i stations build) albo podaj --root istniejącego "
        "katalogu danych",
    ),
    "hint_wrong_root": Text(
        "Give a root of the right kind: --root, and --raw-root for the raw root that "
        "series build and stations build read; a store holding both kinds is split once "
        '(USAGE, "Splitting a store")',
        "Podaj katalog właściwego rodzaju: --root oraz --raw-root dla katalogu surowego, "
        "który czytają series build i stations build; magazyn z obydwoma rodzajami "
        'rozdziela się raz (USAGE, "Splitting a store")',
    ),
    "hint_writes_disabled": Text(
        "Call with check: true for the plan; a write needs the server started with "
        "obserwator mcp --allow-writes",
        "Wywołaj z check: true, aby dostać plan; zapis wymaga serwera uruchomionego "
        "przez obserwator mcp --allow-writes",
    ),
    "hint_allow_dir": Text(
        "Give a path inside a directory of --allow-dir; the user adds one with "
        "obserwator mcp --allow-dir DIR",
        "Podaj ścieżkę w katalogu z --allow-dir; użytkownik dodaje go przez "
        "obserwator mcp --allow-dir KATALOG",
    ),
    "hint_source_unavailable": Text(
        "Retry the same command later; details.url is the requested address",
        "Ponów tę samą komendę później; details.url to żądany adres",
    ),
    "hint_not_found": Text(
        "obserwator store list lists the versions the store holds",
        "obserwator store list wypisuje wersje zapisane w magazynie",
    ),
    "hint_series_build": Text(
        "Build it with obserwator series build --dataset {dataset}",
        "Zbuduj go: obserwator series build --dataset {dataset}",
    ),
    "hint_store_catalog": Text(
        "Build it with obserwator stations build --provider {provider}",
        "Zbuduj go: obserwator stations build --provider {provider}",
    ),
    "hint_pmaxtp_sync": Text(
        "Store the cell with obserwator pmaxtp sync --method {method} --ind-x {cell_x} "
        "--ind-y {cell_y}",
        "Zapisz komórkę: obserwator pmaxtp sync --method {method} --ind-x {cell_x} "
        "--ind-y {cell_y}",
    ),
}
