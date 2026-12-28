"""Messages of ``store/catalog.py``."""

from obserwator.messages import Text

MESSAGES = {
    "camels_unreadable": Text(
        "The stored release of CAMELS-PL cannot be read: {path}: {reason}",
        "Nie można odczytać zapisanego wydania CAMELS-PL: {path}: {reason}",
    ),
    "camels_not_used": Text(
        "No release of CAMELS-PL ({dataset}) is stored, or CAMELS is off: its gauges' "
        "places are not used (optional)",
        "Nie zapisano wydania CAMELS-PL ({dataset}) albo CAMELS jest wyłączony: położeń "
        "jego wodowskazów się nie używa (nieobowiązkowe)",
    ),
    "version_directory_collision": Text(
        "A version directory collision: {target}",
        "Kolizja katalogu wersji: {target}",
    ),
    "empty_outline_polygon_has_no": Text(
        "An empty outline: the polygon has no edges",
        "Pusty obrys: wielokąt nie ma krawędzi",
    ),
    "timeout_waiting": Text(
        "Timeout waiting for {url}",
        "Przekroczono czas oczekiwania na {url}",
    ),
    "http_error": Text(
        "HTTP error {status_code} for {url}",
        "Błąd HTTP {status_code} dla {url}",
    ),
    "connection_error": Text(
        "Connection error to {url}: {exc}",
        "Błąd połączenia z {url}: {exc}",
    ),
    "corrupt_archive_version": Text(
        "A corrupt archive version: {parent}",
        "Uszkodzona wersja archiwum: {parent}",
    ),
    "invalid_json_response_from": Text(
        "Invalid JSON response from {url}",
        "Niepoprawna odpowiedź JSON z {url}",
    ),
    "unexpected_format_response_from": Text(
        "Unexpected format of the response from {url}",
        "Nieoczekiwany format odpowiedzi z {url}",
    ),
    "user_location_file_must_have": Text(
        "The user location file must have the columns "
        "station_code,latitude,longitude[,source]; found {found}",
        "Plik położeń użytkownika musi mieć kolumny "
        "station_code,latitude,longitude[,source]; znaleziono {found}",
    ),
    "local_location_file_has_unsupported": Text(
        "The local location file {static_locations} has an unsupported header "
        "{found}; the columns station_code,latitude,longitude are required — "
        "generate the file again with python -m obserwator.reference_data",
        "Lokalny plik położeń {static_locations} ma nieobsługiwany nagłówek {found}; "
        "wymagane kolumny station_code,latitude,longitude — wygeneruj plik ponownie "
        "poleceniem python -m obserwator.reference_data",
    ),
    "field_stations_not_object": Text(
        "the field stations is not an object",
        "pole stations nie jest obiektem",
    ),
    "unreadable_series_index": Text(
        "Unreadable series index {relative}: {exc}",
        "Nieczytelny indeks szeregu {relative}: {exc}",
    ),
    "station_codes_appear_both_hydro": Text(
        "The station codes appear in both the {first} and the {second} family: "
        "{shared}",
        "Kody stacji występują jednocześnie w rodzinie {first} i {second}: {shared}",
    ),
    "source_unknown_object_type": Text(
        "Source {source}: object {code} has an unknown OBJECT_TYPE {value!r} "
        "(neither bore nor spring); its groundwater_kind is null",
        "Źródło {source}: obiekt {code} ma nieznany OBJECT_TYPE {value!r} (ani bore, "
        "ani spring); jego groundwater_kind to null",
    ),
    "number_out_range": Text(
        "the number {value} is out of range",
        "liczba {value} poza zakresem",
    ),
    "unknown_unit": Text(
        "unknown unit {unit!r}",
        "nieznana jednostka {unit!r}",
    ),
    "cannot_read_user_location_file": Text(
        "Cannot read the user location file: {path}",
        "Nie można odczytać pliku położeń użytkownika: {path}",
    ),
    "cannot_read_local_location_file": Text(
        "Cannot read the local location file: {path}",
        "Nie można odczytać lokalnego pliku położeń: {path}",
    ),
    "sha_256_does_not_match": Text(
        "the SHA-256 does not match the sidecar",
        "SHA-256 niezgodne z sidecarem",
    ),
    "corrupt_version_station_catalog": Text(
        "A corrupt version of the station catalog {path}: {exc}",
        "Uszkodzona wersja katalogu stacji {path}: {exc}",
    ),
    "source_point_rejected": Text(
        "{code}: the source point {source} ({lon}, {lat}) was rejected — {verdict}",
        "{code}: odrzucono punkt źródła {source} ({lon}, {lat}) — {verdict}",
    ),
    "location_row_invalid_code": Text(
        "Row {line}: invalid station code '{code}' in the location file",
        "Wiersz {line}: niepoprawny kod stacji '{code}' w pliku położeń",
    ),
    "location_row_repeated_code": Text(
        "Row {line}: repeated station code {code} in the location file",
        "Wiersz {line}: powtórzony kod stacji {code} w pliku położeń",
    ),
    "location_row_too_long": Text(
        "Row {line}: station {code} has more cells than the header, so its location is "
        "not read; write the degrees with a point (52.23), not a comma",
        "Wiersz {line}: stacja {code} ma więcej komórek niż nagłówek, więc jej położenia "
        "nie odczytano; stopnie zapisz z kropką (52.23), nie z przecinkiem",
    ),
    "series_index_invalid_code": Text(
        "Series index {relative}: skipped an invalid station code '{code}'",
        "Indeks szeregu {relative}: pominięto niepoprawny kod stacji '{code}'",
    ),
    "list_invalid_code": Text(
        "List {kind}: skipped an invalid station code '{code}'",
        "Lista {kind}: pominięto niepoprawny kod stacji '{code}'",
    ),
    "list_repeated_code": Text(
        "List {kind}: repeated station code {code} ({list_row_text} and "
        "{list_row_text_2}); the catalog uses the first row",
        "Lista {kind}: powtórzony kod stacji {code} ({list_row_text} oraz "
        "{list_row_text_2}); katalog używa pierwszego wiersza",
    ),
    "short_code": Text(
        "short code {short_code}",
        "kod krótki {short_code}",
    ),
    "api_invalid_code": Text(
        "API {api_kind}: skipped an invalid station code '{code}'",
        "API {api_kind}: pominięto niepoprawny kod stacji '{code}'",
    ),
    "user_locations_unknown_codes": Text(
        "User location file: {count} codes outside the lists, APIs, static file and "
        "series (e.g. {unknown}); the user file only completes locations",
        "Plik położeń użytkownika: {count} kodów spoza list, API, pliku statycznego "
        "i szeregów (np. {unknown}); plik użytkownika uzupełnia tylko położenia",
    ),
    "source_invalid_code": Text(
        "Source {source}: skipped an invalid station code '{code}'",
        "Źródło {source}: pominięto niepoprawny kod stacji '{code}'",
    ),
    "source_repeated_code": Text(
        "Source {source}: repeated station code {code}; the catalog uses the first row",
        "Źródło {source}: powtórzony kod stacji {code}; katalog używa pierwszego "
        "wiersza",
    ),
    "user_locations_unknown_codes_chmu": Text(
        "User location file: {count} codes outside the ČHMÚ metadata and series "
        "(e.g. {unknown}); the user file only completes locations",
        "Plik położeń użytkownika: {count} kodów spoza metadanych ČHMÚ i szeregów "
        "(np. {unknown}); plik użytkownika uzupełnia tylko położenia",
    ),
    "missing_file": Text(
        "missing file {path}",
        "brak pliku {path}",
    ),
    "location_file_detail": Text(
        "location file {source}: {detail}",
        "plik położeń {source}: {detail}",
    ),
    "codes_stations": Text(
        "{count} station codes",
        "{count} kodów stacji",
    ),
    "codes_outside_catalog": Text(
        "{count} codes outside the catalog (e.g. {absent})",
        "{count} kodów spoza katalogu (np. {absent})",
    ),
    "stations_other_meteo_kind": Text(
        "{count} stations with another meteo_kind (e.g. {changed})",
        "{count} stacji z innym meteo_kind (np. {changed})",
    ),
    "codes_stations_in_catalog": Text(
        "{count} station codes in the catalog",
        "{count} kodów stacji w katalogu",
    ),
    "series_indexes": Text(
        "series indexes: {series_detail}",
        "indeksy szeregów: {series_detail}",
    ),
    "checked_catalog_sources": Text(
        "Checked the sources of the station catalog",
        "Sprawdzono źródła katalogu stacji",
    ),
    "location_from_source": Text(
        "Location from {source}: {number} stations",
        "Położenie z {source}: {number} stacji",
    ),
    "user_file_sources": Text(
        "Sources in the user file: {labels}",
        "Źródła w pliku użytkownika: {labels}",
    ),
    "location_conflicts": Text(
        "{count} stations with valid source locations that differ by more than their "
        "uncertainty (chosen by source precedence): {conflicts}",
        "{count} stacji z poprawnymi położeniami źródeł różniącymi się bardziej niż "
        "ich niepewność (wybrano według pierwszeństwa źródeł): {conflicts}",
    ),
    "series_only_stations": Text(
        "{count} stations only from series indexes (historical, active=false): "
        "{series_only}",
        "{count} stacji wyłącznie z indeksów szeregów (historyczne, active=false): "
        "{series_only}",
    ),
    "stations_without_location": Text(
        "{without} stations without a location (geometry=null)",
        "{without} stacji bez położenia (geometry=null)",
    ),
    "catalog_unchanged": Text(
        "Station catalog unchanged",
        "Katalog stacji bez zmian",
    ),
    "catalog_published": Text(
        "Station catalog: {name}",
        "Katalog stacji: {name}",
    ),
    "source_read": Text(
        "Station source {server_path}",
        "Źródło stacji {server_path}",
    ),
    "missing_sources": Text(
        "The store {root} lacks station sources of the catalog: {datasets}",
        "W magazynie {root} brakuje źródeł stacji katalogu: {datasets}",
    ),
    "hint_sync_sources": Text(
        "Download them with obserwator store sync --root {root} --datasets {datasets}",
        "Pobierz je: obserwator store sync --root {root} --datasets {datasets}",
    ),
    "source_not_stored": Text(
        "source {source}: not in the store ({dataset})",
        "źródło {source}: brak w magazynie ({dataset})",
    ),
    "source_detail": Text(
        "source {source}: {file}",
        "źródło {source}: {file}",
    ),
    "details_not_stored": Text(
        "source {source}: not in the store ({dataset}); optional, without it the "
        "catalog has no station details of hydro.imgw.pl",
        "źródło {source}: brak w katalogu surowym ({dataset}); nieobowiązkowe, bez "
        "niego katalog nie ma szczegółów stacji z hydro.imgw.pl",
    ),
    "groundwater_not_stored": Text(
        "source {source}: not in the store ({dataset}); optional, without it the "
        "catalog takes no name, kind or location of ČHMÚ's groundwater objects from it",
        "źródło {source}: brak w katalogu surowym ({dataset}); nieobowiązkowe, bez "
        "niego katalog nie bierze z niego nazw, rodzajów ani położeń obiektów wód "
        "podziemnych ČHMÚ",
    ),
    # PIG-PIB (ADR-035): the night's capture of mwp_auto lists the automatic points
    "automatic_not_stored": Text(
        "source {source}: no capture of the automatic points in the store ({dataset}); "
        "optional, without it the catalog names no point automatic",
        "źródło {source}: brak w katalogu surowym zapisu punktów automatycznych "
        "({dataset}); nieobowiązkowe, bez niego katalog nie oznacza punktów jako "
        "automatycznych",
    ),
    "groundwater_sources_missing": Text(
        "The data root holds groundwater series of ČHMÚ, but the store {raw} holds "
        "neither the list nor the current metadata of its groundwater objects: the "
        "catalog gives them without a name, kind or location. obserwator store sync "
        "--root {raw} --datasets {datasets} stores them",
        "Katalog danych ma szeregi wód podziemnych ČHMÚ, ale katalog surowy {raw} "
        "nie ma ani wykazu, ani bieżących metadanych jego obiektów wód podziemnych: "
        "katalog poda je bez nazwy, rodzaju i położenia. obserwator store sync "
        "--root {raw} --datasets {datasets} je zapisze",
    ),
    "details_absent": Text(
        "Station source {server_path}: not in the store (optional)",
        "Źródło stacji {server_path}: brak w katalogu surowym (nieobowiązkowe)",
    ),
    "details_missing": Text(
        "The store {root} holds no station details of hydro.imgw.pl ({dataset}): the "
        "catalog has no warning and alarm levels, absolute extremes, gauge zero, "
        "river kilometre, catchment area, year of establishment, province or "
        "district of IMGW-PIB's hydrological stations. obserwator store sync --root "
        "{root} --datasets {dataset} stores them (one request per station of the "
        "hydro.imgw.pl map)",
        "Katalog surowy {root} nie ma szczegółów stacji z hydro.imgw.pl ({dataset}): "
        "katalog nie poda stanów ostrzegawczych i alarmowych, absolutnych ekstremów, "
        "zera wodowskazu, kilometra rzeki, powierzchni zlewni, roku założenia, "
        "województwa ani powiatu stacji hydrologicznych IMGW-PIB. Zapisze je "
        "obserwator store sync --root {root} --datasets {dataset} (jedno zapytanie "
        "na stację mapy hydro.imgw.pl)",
    ),
    "meteo_details_missing": Text(
        "The store {root} holds no meteorological station details of hydro.imgw.pl "
        "({dataset}): the catalog has no elevation of IMGW-PIB's meteorological "
        "stations and no location of those the current-data API does not report. "
        "obserwator store sync --root {root} --datasets {dataset} stores them (one "
        "request per station of the meteorological map of hydro.imgw.pl)",
        "Katalog surowy {root} nie ma szczegółów stacji meteorologicznych z "
        "hydro.imgw.pl ({dataset}): katalog nie poda wysokości stacji "
        "meteorologicznych IMGW-PIB ani położenia tych, których nie podaje API "
        "danych bieżących. Zapisze je obserwator store sync --root {root} --datasets "
        "{dataset} (jedno zapytanie na stację mapy meteorologicznej hydro.imgw.pl)",
    ),
    "static_missing": Text(
        "No local location file {static_path} (source static): the station locations "
        "of the hydro.imgw.pl map were skipped. IMGW-PIB data are not shipped with "
        "Obserwator: python -m obserwator.reference_data downloads the file; then run "
        "stations build again",
        "Brak lokalnego pliku położeń {static_path} (źródło static): pominięto położenia "
        "stacji z mapy hydro.imgw.pl. Dane IMGW-PIB nie są dołączone do Obserwatora: "
        "plik pobiera python -m obserwator.reference_data; potem uruchom ponownie "
        "stations build",
    ),
    "static_missing_stations": Text(
        "No local location file {static_path} (source static): {count} hydrological "
        "stations of the hydro.imgw.pl map have no location (e.g. {example}), since "
        "the current-data API gives no valid point for them. IMGW-PIB data are not "
        "shipped with Obserwator: python -m obserwator.reference_data downloads the "
        "file; then run stations build again",
        "Brak lokalnego pliku położeń {static_path} (źródło static): {count} stacji "
        "hydrologicznych z mapy hydro.imgw.pl nie ma położenia (np. {example}), bo API "
        "danych bieżących nie podaje dla nich poprawnego punktu. Dane IMGW-PIB nie są "
        "dołączone do Obserwatora: plik pobiera python -m obserwator.reference_data; "
        "potem uruchom ponownie stations build",
    ),
    "meteo_kind_without_series": Text(
        "meteo_kind is null for every meteorological station: it comes from the "
        "current series of {datasets} in the data root {root}, which holds none of "
        "them. Build them (obserwator series build --root {root} --raw-root {raw} "
        "--dataset {dataset}, one call per dataset), then run stations build again",
        "meteo_kind jest pusty dla każdej stacji meteorologicznej: pochodzi z "
        "bieżących szeregów {datasets} w katalogu danych {root}, a nie ma w nim "
        "żadnego z nich. Zbuduj je (obserwator series build --root {root} --raw-root "
        "{raw} --dataset {dataset}, jedno wywołanie na zbiór), potem uruchom ponownie "
        "stations build",
    ),
    "meteo_kind_partial_series": Text(
        "meteo_kind comes from the current series of {sources} in the data root "
        "{root} (synop before climate before precipitation); the data root lacks "
        "{datasets}, so a station of a missing series has a lower kind or none. "
        "obserwator series build --root {root} --raw-root {raw} --dataset {dataset} "
        "builds one; then run stations build again",
        "meteo_kind pochodzi z bieżących szeregów {sources} w katalogu danych {root} "
        "(synop przed climate przed precipitation); w katalogu danych brak "
        "{datasets}, więc stacja z brakującego szeregu ma niższy rodzaj albo żaden. "
        "Szereg buduje obserwator series build --root {root} --raw-root {raw} "
        "--dataset {dataset}; potem uruchom ponownie stations build",
    ),
    "catalog_built": Text(
        "Built the catalog of {count} stations",
        "Zbudowano katalog {count} stacji",
    ),
    "source_checked": Text(
        "Checked {server_path}",
        "Sprawdzono {server_path}",
    ),
    "station_catalog_version": Text(
        "station catalog: {version}",
        "katalog stacji: {version}",
    ),
    "no_version": Text(
        "no version",
        "brak wersji",
    ),
}
