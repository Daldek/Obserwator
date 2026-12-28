"""Messages of ``api/discovery.py``, ``api/errors.py``, ``api/instance.py``, ``api/main.py``, ``api/public.py``, ``api/routes/commands.py``, ``api/schemas.py``."""

from obserwator.messages import Text

MESSAGES = {
    # The version line at the head of a regulamin (DEV-15.7), read by /api/v1/server.
    "terms_version": Text("Version {version}", "Wersja {version}"),
    "server_sets_option": Text(
        "The server sets the option {name} ({variable}); remove it from the request",
        "Opcję {name} ustawia serwer ({variable}); usuń ją z żądania",
    ),
    "option_command_available_only_locally": Text(
        "The option {name} of the command {name_2} is available only locally (CLI "
        "and Python), not in REST",
        "Opcja {name} komendy {name_2} jest dostępna wyłącznie lokalnie (CLI i "
        "Python), nie w REST",
    ),
    "unknown_query_parameter_options_command": Text(
        "Unknown query parameter {name!r}: the options of the command {name_2} are "
        "given in the JSON body, only check in the query",
        "Nieznany parametr zapytania {name!r}: opcje komendy {name_2} podaje się w "
        "ciele JSON, a w zapytaniu wyłącznie check",
    ),
    "unknown_parameter_command_available": Text(
        "Unknown parameter {name!r} of the command {name_2}; available: {allowed}",
        "Nieznany parametr {name!r} komendy {name_2}; dostępne: {allowed}",
    ),
    "parameter_given_more_than_once": Text(
        "The parameter {name} is given more than once",
        "Parametr {name} podano więcej niż raz",
    ),
    "parameter_check_given_once_value": Text(
        "The parameter check is given once, with the value true or false: {values}",
        "Parametr check podaje się raz, z wartością true albo false: {values}",
    ),
    "writing_store_over_rest_disabled": Text(
        "Writing to the store over REST is disabled (OBSERWATOR_STORE_WRITES_ENABLED)",
        "Zapis do magazynu przez REST jest wyłączony (OBSERWATOR_STORE_WRITES_ENABLED)",
    ),
    "writing_store_needs_configured_obserwator": Text(
        "Writing to the store needs the server's run key: keys/obserwator-api.key of "
        "its configuration directory or the file OBSERWATOR_API_KEY_FILE names",
        "Zapis do magazynu wymaga klucza serwera: keys/obserwator-api.key w jego "
        "katalogu konfiguracji albo pliku, który wskazuje OBSERWATOR_API_KEY_FILE",
    ),
    "missing_invalid_x_api_key": Text(
        "A missing or invalid X-API-Key header",
        "Brak lub niepoprawny nagłówek X-API-Key",
    ),
    "root_not_configured": Text(
        "The root is not configured: set {variable} to the absolute path of the "
        "root on the server",
        "Katalog nie jest skonfigurowany: ustaw {variable} na bezwzględną ścieżkę "
        "katalogu na serwerze",
    ),
    "root_must_be_absolute": Text(
        "{variable} must be an absolute path",
        "{variable} musi być ścieżką bezwzględną",
    ),
    "invalid_root": Text(
        "Invalid {variable}: {detail}",
        "Niepoprawny {variable}: {detail}",
    ),
    "version_must_path_relative_store": Text(
        "The version must be a path relative to the store, without '..', '\\' and "
        "empty segments: {text!r}",
        "Wersja musi być ścieżką względną do magazynu, bez '..', '\\' i pustych "
        "segmentów: {text!r}",
    ),
    "version_command_must_lie_under": Text(
        "The version of the command {name} must lie under {kind}/versions/ of the "
        "store: {text!r}",
        "Wersja komendy {name} musi leżeć pod {kind}/versions/ magazynu: {text!r}",
    ),
    "version_must_not_lead_through": Text(
        "The version must not lead through a link: {text!r}",
        "Wersja nie może prowadzić przez dowiązanie: {text!r}",
    ),
    "no_version_store": Text(
        "No version in the store: {text}",
        "Brak wersji w magazynie: {text}",
    ),
    "server_does_not_provide_user": Text(
        "The server does not provide user location files: OBSERWATOR_USER_LOCATIONS_DIR "
        "must name an existing absolute directory",
        "Serwer nie udostępnia plików położeń użytkownika: OBSERWATOR_USER_LOCATIONS_DIR "
        "musi wskazywać istniejący katalog bezwzględny",
    ),
    "give_only_name_location_file": Text(
        "Give only the name of a location file from OBSERWATOR_USER_LOCATIONS_DIR: {name!r}",
        "Podaj samą nazwę pliku położeń z OBSERWATOR_USER_LOCATIONS_DIR: {name!r}",
    ),
    "location_file_must_not_link": Text(
        "A location file must not be a link: {name!r}",
        "Plik położeń nie może być dowiązaniem: {name!r}",
    ),
    "no_location_file": Text(
        "No location file: {name}",
        "Brak pliku położeń: {name}",
    ),
    "temporary_directory_in_root": Text(
        "The temporary directory of the server lies in the root {variable}; change "
        "TMPDIR",
        "Katalog tymczasowy serwera leży w katalogu {variable}; zmień TMPDIR",
    ),
    "plan_concerns_another_root": Text(
        'The plan concerns another root than {variable} (root must be ".")',
        'Plan dotyczy innego katalogu niż {variable} (root musi być ".")',
    ),
    "invalid_obserwator_plan_1_plan": Text(
        "Invalid obserwator-plan/1 plan: {detail}",
        "Niepoprawny plan obserwator-plan/1: {detail}",
    ),
    "option_limit_may_most_obserwator": Text(
        "The option limit may be at most {maximum} (OBSERWATOR_API_MAX_LIMIT): {limit}",
        "Opcja limit może wynosić co najwyżej {maximum} (OBSERWATOR_API_MAX_LIMIT): {limit}",
    ),
    "operation_was_interrupted_without_report": Text(
        "The operation was interrupted without a report; REST does not pass "
        "cancellation on",
        "Operację przerwano bez raportu; REST nie przekazuje anulowania",
    ),
    "root_unavailable": Text(
        "The root at {variable} is unavailable: {problems}",
        "Katalog pod {variable} jest niedostępny: {problems}",
    ),
    "invalid_parameters_or_body": Text(
        "Invalid parameters or request body",
        "Niepoprawne parametry lub ciało żądania",
    ),
    "unexpected_server_error": Text(
        "Unexpected error of the Obserwator server; the details are in the server log",
        "Nieoczekiwany błąd serwera Obserwatora; szczegóły w dzienniku serwera",
    ),
    "unknown_route": Text("Unknown route", "Nieznana trasa"),
    "method_not_allowed": Text(
        "The method {method} is not allowed for {path}",
        "Metoda {method} jest niedozwolona dla {path}",
    ),
    "no_provider_served": Text(
        "This instance serves the stations of no provider",
        "Ta instancja nie udostępnia stacji żadnego dostawcy",
    ),
    "command_touches_off_provider": Text(
        "{command} would also process the data of {provider} in the data root, which "
        "this instance does not serve; run it with the command line",
        "{command} przetworzyłoby także dane {provider} z katalogu danych, których ta "
        "instancja nie udostępnia; uruchom je z wiersza poleceń",
    ),
    "capture_private": Text(
        "{dataset} is not served by this server: its captures are private "
        "([obserwator.capture]); the command line reads them",
        "{dataset} nie jest udostępniany przez ten serwer: jego zapisy są prywatne "
        "([obserwator.capture]); czyta je wiersz poleceń",
    ),
    "current_private": Text(
        "This server does not ask for {dataset}: its operator has not made the source "
        "public ([obserwator.capture])",
        "Ten serwer nie pyta o {dataset}: jego operator nie ustawił tego źródła jako "
        "publiczne ([obserwator.capture])",
    ),
    "series_private": Text(
        "{dataset} is not served by this server: it is built from private captures "
        "([obserwator.capture]); the command line reads it",
        "{dataset} nie jest udostępniany przez ten serwer: powstaje z prywatnych "
        "zapisów ([obserwator.capture]); czyta go wiersz poleceń",
    ),
    "files_private": Text(
        "{dataset} is not served by this server: its provider file or "
        "[obserwator.capture] makes its data private; the command line reads them",
        "{dataset} nie jest udostępniany przez ten serwer: jego plik dostawcy albo "
        "[obserwator.capture] czyni jego dane prywatnymi; czyta je wiersz poleceń",
    ),
    "dataset_restricted": Text(
        "{dataset} is not served by this server: it is under the E-OBS data policy "
        '(e_obs = "on" of [obserwator.instance] serves it); the command line reads it',
        "{dataset} nie jest udostępniany przez ten serwer: podlega polityce danych "
        'E-OBS (udostępnia go e_obs = "on" w [obserwator.instance]); czyta go wiersz '
        "poleceń",
    ),
    # The public mode of the REST server (api_public, ADR-044; Nogat DEV-15.9).
    "reading": Text(
        "The server still reads its data root for the first time. Try again in "
        "{seconds} s.",
        "Serwer jeszcze czyta swój katalog danych po raz pierwszy. Spróbuj ponownie za "
        "{seconds} s.",
    ),
    "current_reading": Text(
        "The provider's current data are still being read. Try again in {seconds} s.",
        "Bieżące dane dostawcy są jeszcze wczytywane. Spróbuj ponownie za {seconds} s.",
    ),
    "reading_failed": Text(
        "The data root could not be read; the next request reads it again",
        "Nie udało się odczytać katalogu danych; przeczyta go następne żądanie",
    ),
    "rate_limited": Text(
        "Too many requests. Try again in {seconds} s.",
        "Zbyt wiele żądań. Spróbuj ponownie za {seconds} s.",
    ),
    "public_read_only": Text(
        "The public API only reads: {method} {path} is refused (OBSERWATOR_API_PUBLIC)",
        "Publiczne API służy tylko do odczytu: {method} {path} jest odrzucone "
        "(OBSERWATOR_API_PUBLIC)",
    ),
    "public_live": Text(
        "A server for the public never asks a data provider for a request: {command} "
        "is refused",
        "Serwer publiczny nie pyta dostawcy danych na żądanie: komenda {command} jest "
        "odrzucona",
    ),
    "public_hint_store": Text(
        "Search the station catalogs of the server instead: source=store",
        "Zamiast tego szukaj w katalogach stacji serwera: source=store",
    ),
    "public_by_station": Text(
        "A server for the public gives current data only from a snapshot of a whole "
        "answer, and the {kind} current data of {provider} are read station by station",
        "Serwer publiczny podaje dane bieżące tylko z migawki całej odpowiedzi, a dane "
        "bieżące {kind} dostawcy {provider} czyta się stacja po stacji",
    ),
    "current_data_kept": Text(
        "The data provider does not answer now; these data were fetched at {fetched_at}",
        "Dostawca danych teraz nie odpowiada; te dane pobrano {fetched_at}",
    ),
    "upstream_records": Text(
        "{source}: answered in {duration_ms} ms, {records} records",
        "{source}: odpowiedź w {duration_ms} ms, rekordów: {records}",
    ),
    "upstream_ok": Text(
        "{source}: answered in {duration_ms} ms",
        "{source}: odpowiedź w {duration_ms} ms",
    ),
    "upstream_failed": Text(
        "{source}: failed after {duration_ms} ms, {code}: {reason}",
        "{source}: błąd po {duration_ms} ms, {code}: {reason}",
    ),
}
