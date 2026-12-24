"""Messages of ``config.py``."""

from obserwator.messages import Text

MESSAGES = {
    "cannot_use_settings_file": Text(
        "Cannot use the settings file {path}: {error}",
        "Nie można użyć pliku ustawień {path}: {error}",
    ),
    "short_secret": Text(
        "{name} is shorter than {minimum} bytes; give a random key of at least "
        "{minimum} bytes (e.g. openssl rand -hex 32)",
        "{name} jest krótszy niż {minimum} bajtów; podaj losowy klucz o długości co "
        "najmniej {minimum} bajtów (np. openssl rand -hex 32)",
    ),
    "secret_file_mode": Text(
        "{name} names a file that group or others may access (mode {mode}); make it "
        "0600, owned by the service's user",
        "{name} wskazuje plik, do którego mają dostęp grupa lub inni (tryb {mode}); "
        "ustaw tryb 0600 i właściciela: użytkownika usługi",
    ),
    "secret_file_encoding": Text(
        "{name} names a file in {encoding}, not UTF-8, so no key is read from it; "
        "save it as UTF-8 (in Windows PowerShell 5.1: Set-Content -Encoding utf8)",
        "{name} wskazuje plik w kodowaniu {encoding}, nie UTF-8, więc nie odczytano z "
        "niego klucza; zapisz go w UTF-8 (w Windows PowerShell 5.1: Set-Content "
        "-Encoding utf8)",
    ),
    "secret_file_not_utf8": Text(
        "{name} names a file that is not UTF-8 text, so no key is read from it; save "
        "it as UTF-8",
        "{name} wskazuje plik, który nie jest tekstem UTF-8, więc nie odczytano z niego "
        "klucza; zapisz go w UTF-8",
    ),
    "secret_file_unreadable": Text(
        "{name} is a key file that is missing, unreadable or blank, so there is no key; "
        "no other place is read instead",
        "{name} to plik klucza, którego brakuje, nie da się go odczytać albo jest pusty, "
        "więc klucza nie ma; żadne inne miejsce go nie zastępuje",
    ),
    "deprecated_credential": Text(
        "{name} is deprecated and removed in v4.0.0: put the key in {key_file} of the "
        "configuration directory of nogat, or in a file {file_variable} names, and "
        "unset {name}",
        "{name} jest wycofywana i znika w v4.0.0: zapisz klucz w pliku {key_file} "
        "katalogu konfiguracji nogat albo w pliku, który wskazuje {file_variable}, i "
        "usuń {name}",
    ),
    "credential_in_environment": Text(
        "{name} holds a key, and a key is read from a file only: put it in {key_file} "
        "of the configuration directory of nogat, or in a file {file_variable} names, "
        "and unset {name}",
        "{name} zawiera klucz, a klucz czyta się wyłącznie z pliku: zapisz go w "
        "{key_file} katalogu konfiguracji nogat albo w pliku, który wskazuje "
        "{file_variable}, i usuń {name}",
    ),
    "deprecated_api_public": Text(
        "api_public is deprecated and removed in v4.0.0: a server for clients outside "
        "this computer serves a front that has a key of its own. Put the front's name "
        "and key in {key_file} of the configuration directory of nogat, or in a file "
        "{file_variable} names, and unset api_public",
        "api_public jest wycofywane i znika w v4.0.0: serwer dla klientów spoza tego "
        "komputera obsługuje front z własnym kluczem. Zapisz nazwę i klucz frontu w "
        "pliku {key_file} katalogu konfiguracji nogat albo w pliku, który wskazuje "
        "{file_variable}, i usuń api_public",
    ),
    "deprecated_default_port": Text(
        "No port is set, so the server uses {port}, the default of 3.x; from v4.0.0 "
        "the default is {registered}. Set the port: --port, OBSERWATOR_PORT or "
        "[obserwator] port",
        "Nie ustawiono portu, więc serwer używa {port}, domyślnego w wersjach 3.x; od "
        "v4.0.0 domyślny jest {registered}. Ustaw port: --port, OBSERWATOR_PORT albo "
        "[obserwator] port",
    ),
    "secret_refused": Text(
        "{problem}. With [obserwator.instance] the server does not start with a "
        "weak or unreadable key or token (ADR-025).",
        "{problem}. Z sekcją [obserwator.instance] serwer nie uruchamia się ze "
        "słabym ani nieczytelnym kluczem lub tokenem (ADR-025).",
    ),
    "provider_key_missing": Text(
        "{provider} needs an API key and none is set",
        "{provider} wymaga klucza API, a żaden nie jest ustawiony",
    ),
    "provider_key_rejected": Text(
        "{provider} rejected the API key",
        "{provider} odrzucił klucz API",
    ),
    "provider_key_hint": Text(
        "Put the key in {key_file} of the configuration directory of nogat, a file of "
        "mode 0600, or set {file_variable} to such a file in the environment or .env "
        "(nogat.toml is not read for keys)",
        "Zapisz klucz w pliku {key_file} katalogu konfiguracji nogat, w trybie 0600, "
        "albo wskaż taki plik zmienną {file_variable} w środowisku lub w .env (klucza "
        "nie czyta się z nogat.toml)",
    ),
    "provider_key_renew": Text(
        "Check the key in {key_file} or in the file of {file_variable} and renew it "
        "with the provider if it has expired",
        "Sprawdź klucz w {key_file} albo w pliku z {file_variable} i odnów go u "
        "dostawcy, jeśli wygasł",
    ),
    "api_keys_deprecated": Text(
        "{path} holds the REST API keys of obserwator admin, which nothing checks; "
        "the command and the file are removed in v4.0.0. Delete the file: REST "
        "writes use the key of keys/obserwator-api.key or OBSERWATOR_API_KEY_FILE.",
        "{path} zawiera klucze REST API polecenia obserwator admin, których nic nie "
        "sprawdza; polecenie i plik znikają w v4.0.0. Usuń plik: zapisy przez REST "
        "używają klucza z keys/obserwator-api.key albo OBSERWATOR_API_KEY_FILE.",
    ),
    "unknown_layout": Text(
        "The root {root} has a layout this Obserwator {version} does not read: "
        "{problems}",
        "Katalog {root} ma układ, którego ten Obserwator {version} nie odczytuje: "
        "{problems}",
    ),
    "unknown_layout_hint": Text(
        "Install the Obserwator release that wrote the root (git tag), or serve a "
        "root of the layout {schema}",
        "Zainstaluj wydanie Obserwatora, które zapisało katalog (tag git), albo "
        "wskaż katalog w układzie {schema}",
    ),
}
