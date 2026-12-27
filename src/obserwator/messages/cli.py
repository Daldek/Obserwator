"""
Messages of the CLI: ``cli/_dispatch.py``, ``_render.py``, ``admin.py``, ``config_cmd.py``, ``main.py``.

The help, the human rendering of a result, the progress and notice lines, the tables and
the prompts of the CLI follow ``--lang`` or ``OBSERWATOR_LANG`` (``pl`` by default); the
envelope of ``--json`` and the JSON error line on the last line of stderr are always
English (AGI-9.2).
"""

from obserwator.messages import Text

MESSAGES = {
    # The help (obserwator.cli._help).
    "help_required_panel": Text("Required options", "Opcje wymagane"),
    "help_optional_panel": Text("Options", "Opcje"),
    "help_commands_panel": Text("Commands", "Komendy"),
    "help_help_option": Text("Show this message and exit.", "Pokaż pomoc i zakończ."),
    "help_old_names": Text(
        "Deprecated until {release}: {names}", "Dawne nazwy, do {release}: {names}"
    ),
    "help_usage": Text("Usage: ", "Użycie: "),
    "help_default": Text("default: {value}", "domyślnie: {value}"),
    "help_unit": Text("unit: {unit}", "jednostka: {unit}"),
    "help_general_panel": Text("Options of every command", "Opcje każdej komendy"),
    "help_examples": Text("Examples", "Przykłady"),
    "help_verbose": Text(
        "Write the diagnostic records to stderr too (the log level debug)",
        "Wypisz na stderr także zapisy diagnostyczne (poziom logów debug)",
    ),
    "help_quiet": Text(
        "Leave out the progress; of the log write the errors only",
        "Pomiń postęp, a z logów wypisz tylko błędy",
    ),
    "help_options_metavar": Text("[OPTIONS]", "[OPCJE]"),
    "help_commands_metavar": Text("COMMAND [ARGS]...", "KOMENDA [ARGUMENTY]..."),
    "help_aborted": Text("Aborted.", "Przerwano."),
    "help_check": Text(
        "Check only: the obserwator-plan/1 plan without writing or downloading data",
        "Tylko sprawdź: plan obserwator-plan/1 bez zapisu i bez pobierania danych",
    ),
    "help_schema": Text(
        "Describe the options of this command (like obserwator commands schema --command) "
        "without running it",
        "Opisz opcje tej komendy (jak obserwator commands schema --command) bez jej "
        "wykonania",
    ),
    "help_json": Text(
        "Machine output: print the obserwator-result/1 envelope as one JSON line instead "
        "of the summary for a person",
        "Wyjście maszynowe: wypisz kopertę obserwator-result/1 jako jedną linię JSON "
        "zamiast podsumowania dla człowieka",
    ),
    "help_lang": Text(
        "Language of the help, of the summary for a person and of the stderr lines "
        "(default: OBSERWATOR_LANG)",
        "Język pomocy, podsumowania dla człowieka i linii stderr (domyślnie: "
        "OBSERWATOR_LANG)",
    ),
    "metavar_text": Text("TEXT", "TEKST"),
    "metavar_number": Text("NUMBER", "LICZBA"),
    "metavar_date": Text("YYYY-MM-DD", "RRRR-MM-DD"),
    "metavar_path": Text("PATH", "ŚCIEŻKA"),
    "metavar_value": Text("VALUE", "WARTOŚĆ"),
    "metavar_list": Text("LIST", "LISTA"),
    "metavar_address": Text("ADDRESS", "ADRES"),
    # Labels of the notices printed to stderr.
    "level_info": Text("Info", "Informacja"),
    "level_warning": Text("Warning", "Ostrzeżenie"),
    # The human rendering of a result (without --json).
    "human_status_ok": Text("Done", "Gotowe"),
    "human_status_partial": Text(
        "Partly done, some items failed", "Częściowo, część pozycji nieudana"
    ),
    "human_status_failed": Text(
        "Failed, no item succeeded", "Nieudane, żadna pozycja się nie udała"
    ),
    "human_status_cancelled": Text("Cancelled", "Przerwano"),
    "human_page": Text("Page: {shown} of {total}", "Strona: {shown} z {total}"),
    "human_attribution": Text(
        "Data sources and terms of use (required with the data):",
        "Źródła danych i warunki korzystania (wymagane razem z danymi):",
    ),
    "human_page_more": Text(
        "Page: {shown} of {total}, more: --cursor {cursor}",
        "Strona: {shown} z {total}, dalej: --cursor {cursor}",
    ),
    "human_no_items": Text("No items", "Brak pozycji"),
    "human_more_rows": Text("… {count} more", "… jeszcze {count}"),
    "human_yes": Text("yes", "tak"),
    "human_no": Text("no", "nie"),
    "human_error": Text("Error: {title}: {message}", "Błąd: {title}: {message}"),
    "human_error_hint": Text(
        "Error: {title}: {message} Hint: {hint}",
        "Błąd: {title}: {message} Wskazówka: {hint}",
    ),
    # Errors of the command line.
    "repeated_option": Text(
        "deprecated: the option {flag} is given more than once and the last value "
        "counts; an error from {release}",
        "deprecated: opcja {flag} podana więcej niż raz, liczy się ostatnia wartość; "
        "od {release} to błąd",
    ),
    "stream_without_envelope": Text(
        "deprecated: with --json this command prints its data lines; from {release} it "
        "prints the envelope and needs --output for the data",
        "deprecated: z --json ta komenda wypisuje linie danych; od {release} wypisze "
        "kopertę, a dane tylko do pliku --output",
    ),
    "invalid_variable": Text(
        "Invalid value {value!r} of the setting {variable}; allowed: {allowed}",
        "Nieprawidłowa wartość {value!r} ustawienia {variable}; dozwolone: {allowed}",
    ),
    "hint_variable": Text(
        "Set {variable} to one of: {allowed}",
        "Ustaw {variable} na jedną z wartości: {allowed}",
    ),
    "unknown_option": Text(
        "Unknown option {option} of the command {path}",
        "Nieznana opcja {option} komendy {path}",
    ),
    "unknown_option_similar": Text(
        "Unknown option {option} of the command {path}; similar: {similar}",
        "Nieznana opcja {option} komendy {path}; podobne: {similar}",
    ),
    "bad_option_usage": Text(
        "Invalid use of the option {option} of the command {path}: a value is "
        "missing or a switch has a value",
        "Nieprawidłowe użycie opcji {option} komendy {path}: brak wartości albo "
        "wartość przy przełączniku",
    ),
    "missing_option": Text(
        "Missing required option {flags} of the command {path}",
        "Brak wymaganej opcji {flags} komendy {path}",
    ),
    "invalid_option_value": Text(
        "Invalid value of the option {flags} of the command {path}",
        "Nieprawidłowa wartość opcji {flags} komendy {path}",
    ),
    "unknown_command": Text(
        "Missing or unknown command after {path}; available: {names}",
        "Brak albo nieznana komenda po {path}; dostępne: {names}",
    ),
    "invalid_call": Text(
        "Invalid call of {path}: the command takes only options in the form "
        "--name value",
        "Nieprawidłowe wywołanie {path}: komenda przyjmuje wyłącznie opcje "
        "--nazwa wartość",
    ),
    "hint_help": Text(
        "{path} --help lists the options and commands",
        "Opcje i komendy wypisuje {path} --help",
    ),
    "hint_similar": Text(
        "Did you mean {similar}? {path} --help lists the options",
        "Czy chodziło o {similar}? Opcje wypisuje {path} --help",
    ),
    "stopped_at_once": Text(
        "The operation was stopped at once (Ctrl+C again)",
        "Operację przerwano natychmiast (ponowne Ctrl+C)",
    ),
    "internal_error": Text(
        "Internal program error ({kind}): {error}",
        "Błąd wewnętrzny programu ({kind}): {error}",
    ),
    "interrupt_requested": Text(
        "Interrupted (Ctrl+C): finishing the current step and returning a partial "
        "result; Ctrl+C again stops at once",
        "Przerwanie (Ctrl+C): kończę bieżący krok i zwracam wynik częściowy; "
        "ponowne Ctrl+C przerywa natychmiast",
    ),
    "mcp_needs_extra": Text(
        "The MCP server needs the extra: {install}",
        "Serwer MCP wymaga dodatku: {install}",
    ),
    "server_needs_extra": Text(
        "The API server needs the api extra (FastAPI, uvicorn): cannot import {module}",
        "Serwer API wymaga dodatku api (FastAPI, uvicorn): nie można zaimportować "
        "{module}",
    ),
    # Help of the commands outside the catalog.
    "app_help": Text(
        "Obserwator downloads, keeps and reads public hydrological, meteorological, "
        "hydrogeological and oceanographic data of several countries; "
        "`obserwator datasets providers` lists the providers. With --json the "
        "result of a catalog command is the JSON envelope obserwator-result/1 on the "
        "standard output, without it a summary for a person; an error is JSON on the "
        "last line of the standard error.",
        "Obserwator pobiera, przechowuje i odczytuje publiczne dane hydrologiczne, "
        "meteorologiczne, hydrogeologiczne i oceanograficzne z kilku krajów; dostawców "
        "wypisuje `obserwator datasets providers`. Z --json wynik "
        "komendy katalogu to koperta JSON obserwator-result/1 na standardowym wyjściu, "
        "bez niej podsumowanie dla człowieka; błąd to JSON w ostatniej linii "
        "standardowego wyjścia błędów.",
    ),
    "version_help": Text(
        "Print the version of the program.", "Wyświetl wersję programu."
    ),
    "server_help": Text(
        "Start the API server: REST and /mcp (with OBSERWATOR_MCP_ENABLED=true).",
        "Uruchom serwer API: REST i /mcp (przy OBSERWATOR_MCP_ENABLED=true).",
    ),
    "server_host_help": Text(
        "Listening address (OBSERWATOR_HOST); 0.0.0.0 answers on every network of the "
        "computer",
        "Adres nasłuchu (OBSERWATOR_HOST); 0.0.0.0 odpowiada w każdej sieci komputera",
    ),
    "server_port_help": Text(
        "Listening port (OBSERWATOR_PORT)", "Port nasłuchu (OBSERWATOR_PORT)"
    ),
    "server_reload_help": Text(
        "Reload the server when the code changes (development mode)",
        "Przeładuj serwer po zmianie kodu (tryb deweloperski)",
    ),
    "server_prepare_help": Text(
        "Start no server: read the data root and keep that reading in cache_dir, so that "
        "the next start of the server answers in seconds. For the first start of a new "
        "version, with the settings of the service; a call that was stopped goes on "
        "where it was",
        "Nie uruchamiaj serwera: odczytaj katalog danych i zachowaj ten odczyt w "
        "cache_dir, żeby następny start serwera odpowiadał po kilku sekundach. Przed "
        "pierwszym startem nowej wersji, z ustawieniami usługi; przerwane wywołanie "
        "zaczyna od miejsca, w którym stanęło",
    ),
    "server_check_help": Text(
        "With --prepare: only say what would be read; no data file is read and nothing "
        "is written",
        "Z --prepare: tylko powiedz, co zostałoby odczytane; nie czyta plików danych i "
        "niczego nie zapisuje",
    ),
    "server_check_alone": Text(
        "The option --check of obserwator server needs --prepare",
        "Opcja --check komendy obserwator server wymaga --prepare",
    ),
    "server_preparing": Text(
        "Reading the data root: {files} files read",
        "Odczyt katalogu danych: przeczytano plików: {files}",
    ),
    "server_ready": Text(
        "The next start of the server answers in seconds, from {file}",
        "Następny start serwera odpowie po kilku sekundach, z {file}",
    ),
    "server_not_ready": Text(
        "The next start of the server first reads the data root: there is no {file}",
        "Następny start serwera najpierw odczyta katalog danych: nie ma pliku {file}",
    ),
    "server_to_read": Text(
        "Current versions in the data root: {versions}; still to read: {read}",
        "Bieżące wersje w katalogu danych: {versions}; do odczytania: {read}",
    ),
    "mcp_help": Text(
        "Run the MCP server for AI agents on the standard input and output.\n\n"
        "The tools of the server are the catalog commands. Without --allow-writes "
        "the server does not write: the writing commands return an obserwator-plan/1 plan.",
        "Uruchom serwer MCP dla agentów AI na standardowym wejściu i wyjściu.\n\n"
        "Narzędzia serwera to komendy katalogu. Bez --allow-writes serwer nie "
        "zapisuje: komendy zapisujące zwracają plan obserwator-plan/1.",
    ),
    "mcp_allow_writes_help": Text(
        "Allow writes (OBSERWATOR_MCP_ALLOW_WRITES): the writing commands return a plan "
        "(check=true) by default and write with check=false",
        "Zezwól na zapis (OBSERWATOR_MCP_ALLOW_WRITES): komendy zapisujące domyślnie "
        "zwracają plan (check=true), a zapisują przy check=false",
    ),
    # obserwator admin
    "admin_help": Text(
        "API key administration (deprecated: nothing checks these keys; removed in "
        "v4.0.0)",
        "Administracja kluczy API (wycofywane: nic nie sprawdza tych kluczy; znika "
        "w v4.0.0)",
    ),
    "admin_deprecated": Text(
        "Deprecated: the API keys of obserwator admin (api_keys.json) are checked by "
        "nothing, and the command and the file are removed in v4.0.0. REST writes use "
        "keys/obserwator-api.key or OBSERWATOR_API_KEY_FILE; the GUI's "
        "admin panel OBSERWATOR_ADMIN_API_KEY or OBSERWATOR_ADMIN_API_KEY_FILE.",
        "Wycofywane: kluczy API polecenia obserwator admin (api_keys.json) nic nie "
        "sprawdza, a polecenie i plik znikają w v4.0.0. Zapisy przez REST używają "
        "keys/obserwator-api.key albo OBSERWATOR_API_KEY_FILE; panel "
        "administracyjny GUI OBSERWATOR_ADMIN_API_KEY albo "
        "OBSERWATOR_ADMIN_API_KEY_FILE.",
    ),
    "admin_keys_help": Text("List the API keys.", "Lista kluczy API."),
    "admin_no_keys": Text("No API keys registered", "Brak zarejestrowanych kluczy API"),
    "admin_keys_title": Text("API keys", "Klucze API"),
    "admin_column_name": Text("Name", "Nazwa"),
    "admin_column_created": Text("Created", "Utworzono"),
    "admin_column_active": Text("Active", "Aktywny"),
    "admin_yes": Text("Yes", "Tak"),
    "admin_no": Text("No", "Nie"),
    "admin_create_help": Text("Create a new API key.", "Utwórz nowy klucz API."),
    "admin_name_help": Text("Name of the key", "Nazwa klucza"),
    "admin_limit_help": Text("Request limit per hour", "Limit zapytań na godzinę"),
    "admin_key_created": Text("API key created!", "Klucz API utworzony!"),
    "admin_name_line": Text("Name: {name}", "Nazwa: {name}"),
    "admin_key_line": Text("Key: {key}", "Klucz: {key}"),
    "admin_limit_line": Text("Limit: {limit} requests/h", "Limit: {limit} zapytań/h"),
    "admin_save_key": Text(
        "Save this key – it cannot be read again!",
        "Zapisz ten klucz – nie będzie można go odczytać ponownie!",
    ),
    "admin_revoke_help": Text("Revoke an API key.", "Unieważnij klucz API."),
    "admin_metavar_id": Text("ID", "IDENTYFIKATOR"),
    "admin_revoke_id_help": Text(
        "ID of the key to revoke (the beginning is enough)",
        "Identyfikator klucza do unieważnienia (wystarczy początek)",
    ),
    "admin_key_revoked": Text(
        "The key {name} was revoked", "Klucz {name} został unieważniony"
    ),
    "admin_key_not_found": Text(
        "Key not found: {key_id}", "Nie znaleziono klucza: {key_id}"
    ),
    "admin_delete_help": Text("Delete an API key.", "Usuń klucz API."),
    "admin_delete_id_help": Text(
        "ID of the key to delete (the beginning is enough)",
        "Identyfikator klucza do usunięcia (wystarczy początek)",
    ),
    "admin_force_help": Text("Delete without confirmation", "Usuń bez potwierdzenia"),
    "admin_needs_yes": Text(
        "Deleting a key without a terminal needs --yes",
        "Usunięcie klucza bez terminala wymaga --yes",
    ),
    "admin_hint_yes": Text(
        "Add --yes to delete without a question", "Dodaj --yes, aby usunąć bez pytania"
    ),
    "admin_hint_keys": Text(
        "obserwator admin keys lists the keys", "Klucze wypisuje obserwator admin keys"
    ),
    "admin_confirm_delete": Text("Delete the key {name}?", "Usunąć klucz {name}?"),
    "admin_key_deleted": Text(
        "The key {name} was deleted", "Klucz {name} został usunięty"
    ),
    "admin_stats_help": Text(
        "Usage statistics of the API keys.", "Statystyki użycia kluczy API."
    ),
    "admin_stats_id_help": Text(
        "ID of the key (optional)", "Identyfikator klucza (opcjonalnie)"
    ),
    "admin_stats_title": Text("API key statistics", "Statystyki kluczy API"),
    "admin_column_requests": Text("Requests", "Zapytania"),
    "admin_active": Text("Active", "Aktywny"),
    "admin_inactive": Text("Inactive", "Nieaktywny"),
    # obserwator store prune
    "prune_help": Text(
        "Delete superseded versions of a slot for good. A version that is current, that "
        "a project pins or that an analysis was computed from stays. Nothing else "
        "deletes a version.",
        "Usuń na zawsze zastąpione wersje slotu. Zostaje wersja bieżąca, przypięta "
        "przez projekt i ta, z której policzono analizę. Nic innego nie usuwa wersji.",
    ),
    "prune_metavar_version": Text("DIRECTORY", "KATALOG"),
    "prune_slot_help": Text(
        "The slot, as store versions shows it; repeat the flag for more",
        "Slot, tak jak pokazuje go store versions; dla kolejnych powtórz flagę",
    ),
    "prune_version_help": Text(
        "Only this version of the slot: its directory relative to the root; repeat the "
        "flag for more. Without it every superseded version of the slot",
        "Tylko ta wersja slotu: jej katalog względem katalogu głównego; dla kolejnych "
        "powtórz flagę. Bez niej każda zastąpiona wersja slotu",
    ),
    "prune_keep_help": Text(
        "The list of the versions projects pin, which archiwista version list-pinned "
        "--json prints",
        "Lista wersji przypiętych przez projekty, którą wypisuje archiwista version "
        "list-pinned --json",
    ),
    "prune_old_list_help": Text(
        "Take a list of --keep older than a day; what was pinned since is not in it",
        "Przyjmij listę z --keep starszą niż dzień; nie ma w niej tego, co przypięto "
        "później",
    ),
    "prune_no_pins_help": Text(
        "--no-pins instead of --keep: no project pins any version",
        "--no-pins zamiast --keep: żaden projekt nie przypina żadnej wersji",
    ),
    "prune_root_help": Text(
        "Root of the slot, by default the configured one",
        "Katalog główny slotu, domyślnie ten z ustawień",
    ),
    "prune_check_help": Text(
        "Show what would go and what stays and why; delete nothing",
        "Pokaż, co zniknie, a co zostanie i dlaczego; niczego nie usuwaj",
    ),
    "prune_yes_help": Text(
        "Delete; without it nothing goes", "Usuń; bez tej flagi nic nie zniknie"
    ),
    # obserwator config
    "config_help": Text(
        "User settings: nogat.toml and environment variables",
        "Ustawienia użytkownika: nogat.toml i zmienne środowiskowe",
    ),
    "config_show_help": Text(
        "Show every setting with its value and source, the credentials (present "
        "or missing) and the data and raw roots.",
        "Pokaż każde ustawienie z wartością i źródłem, dane uwierzytelniające "
        "(ustawione albo brak) oraz katalog danych i katalog surowy.",
    ),
    "config_show_sizes_help": Text(
        "Show sizes in bytes. Scanning both directory trees can be slow on a network share.",
        "Pokaż rozmiary w bajtach. Przeszukanie obu drzew katalogów może długo "
        "potrwać na dysku sieciowym.",
    ),
    "config_default": Text("default", "domyślnie"),
    "config_file_error": Text("error", "błąd"),
    "config_file_exists": Text("exists", "istnieje"),
    "config_file_absent": Text("absent", "brak"),
    "config_file_line": Text(
        "Settings file: {path} ({state})", "Plik ustawień: {path} ({state})"
    ),
    "config_settings_title": Text("Settings:", "Ustawienia:"),
    "config_credentials_title": Text(
        "Credentials (key files and the environment only):",
        "Dane uwierzytelniające (tylko pliki kluczy i środowisko):",
    ),
    "config_credential_from": Text("present, from {source}", "ustawiony, z {source}"),
    "config_credential_present": Text("present", "ustawiony"),
    "config_credential_missing": Text("missing", "brak"),
    "config_store_unset": Text("Data root: not set", "Katalog danych: nie ustawiono"),
    "config_raw_store_unset": Text(
        "Raw root: not set", "Katalog surowy: nie ustawiono"
    ),
    "config_store_no_directory": Text("no directory", "brak katalogu"),
    "config_store_exists": Text(
        "exists (use --sizes to measure)",
        "istnieje (użyj --sizes, aby obliczyć rozmiar)",
    ),
    "config_store": Text(
        "Data root: {root}  [{origin}]  {size}",
        "Katalog danych: {root}  [{origin}]  {size}",
    ),
    "config_raw_store": Text(
        "Raw root: {root}  [{origin}]  {size}",
        "Katalog surowy: {root}  [{origin}]  {size}",
    ),
    "config_instance_none": Text(
        "Instance: none ([obserwator.instance] not set: everything is served)",
        "Instancja: brak (bez [obserwator.instance]: udostępniane jest wszystko)",
    ),
    "config_instance_title": Text(
        "Instance ([obserwator.instance]):", "Instancja ([obserwator.instance]):"
    ),
    "config_capture_title": Text(
        "Captures (spool {spool}; [obserwator.capture]: public or private of each "
        "source):",
        "Zapisy odpowiedzi (bufor {spool}; [obserwator.capture]: public albo private "
        "każdego źródła):",
    ),
    "config_provider_files_title": Text(
        "Provider files ([obserwator] provider_files: the provider each adds):",
        "Pliki dostawców ([obserwator] provider_files: dostawca, którego dodaje każdy):",
    ),
    "config_provider_file_unused": Text(
        "none: the file cannot be used (see the problems)",
        "brak: pliku nie można użyć (zob. problemy)",
    ),
    "config_problems_title": Text("Problems:", "Problemy:"),
    "config_no_problems": Text("Problems: none", "Problemy: brak"),
    "mcp_allow_dir_help": Text(
        "Directory the MCP server may read and write (repeatable); without one a "
        "writing tool only plans",
        "Katalog, który serwer MCP może czytać i zapisywać (opcja powtarzalna); bez "
        "niego narzędzie zapisujące tylko planuje",
    ),
    "gui_help": Text(
        "Obserwator's web GUI: stations on a map, their data and analyses, PMAXTP "
        "(deprecated: removed in v4.0.0).",
        "Web GUI Obserwatora: stacje na mapie, ich dane i analizy, PMAXTP "
        "(wycofywane: znika w v4.0.0).",
    ),
    "gui_deprecated": Text(
        "Deprecated: the web GUI is removed in v4.0.0, not before {first_day}. The site "
        "of the ecosystem moves to Latarnik, its front, which reads obserwator server; the "
        "commands, the library, the REST API and the MCP server stay.",
        "Wycofywane: web GUI znika w v4.0.0, nie wcześniej niż {first_day}. Strona "
        "ekosystemu przechodzi do Latarnika, jego frontu, który czyta obserwator server; komendy, "
        "biblioteka, REST API i serwer MCP zostają.",
    ),
    "gui_serve_help": Text(
        "Deprecated, removed in v4.0.0: the site moves to Latarnik. "
        "Serve the web GUI until Ctrl+C or SIGTERM; it reads the data root and never "
        "writes it. Without sign-in: beyond this computer only as a public GUI "
        "([nogat.operator]) or behind an authenticating proxy.",
        "Wycofywane, znika w v4.0.0: strona przechodzi do Latarnika. "
        "Udostępnij web GUI do Ctrl+C albo SIGTERM; czyta katalog danych i nigdy go "
        "nie zapisuje. Bez logowania: poza tym komputerem tylko jako publiczne GUI "
        "([nogat.operator]) albo za uwierzytelniającym serwerem pośredniczącym.",
    ),
    "gui_host_help": Text(
        "Listening address (127.0.0.1: this computer only)",
        "Adres nasłuchu (127.0.0.1: tylko ten komputer)",
    ),
    "gui_port_help": Text(
        "TCP port (0: a free one, named on standard error)",
        "Port TCP (0: wolny, podany na standardowym wyjściu błędów)",
    ),
    "gui_root_help": Text(
        "Obserwator's data root, read only (default: OBSERWATOR_ROOT, [obserwator] "
        "root of nogat.toml, else <data_dir>/obserwator)",
        "Katalog danych Obserwatora, tylko do odczytu (domyślnie: OBSERWATOR_ROOT, "
        "[obserwator] root z nogat.toml, inaczej <data_dir>/obserwator)",
    ),
    "gui_browser_help": Text(
        "Open the page in the browser, or do not",
        "Otwórz stronę w przeglądarce albo nie",
    ),
}
