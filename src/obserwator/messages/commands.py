"""Messages of ``commands.py``."""

from obserwator.messages import Text

MESSAGES = {
    "unknown_command_available": Text(
        "Unknown command {command!r}; available: {available}",
        "Nieznana komenda {command!r}; dostępne: {available}",
    ),
    "deprecated_command": Text(
        "deprecated: the command {old} is now {new}; {release} removes the old name",
        "deprecated: komenda {old} to teraz {new}; stara nazwa zniknie w {release}",
    ),
    "deprecated_option": Text(
        "deprecated: the option {old} is now {new}; {release} removes the old name",
        "deprecated: opcja {old} to teraz {new}; stara nazwa zniknie w {release}",
    ),
    "deprecated_flag": Text(
        "deprecated: the flag {old} is now {new}; {release} removes the old one",
        "deprecated: flaga {old} to teraz {new}; stara zniknie w {release}",
    ),
    "option_must_boolean_true_false": Text(
        "The option {name} must be a boolean, true or false: {value!r}",
        "Opcja {name} musi mieć wartość logiczną true albo false: {value!r}",
    ),
    "option_must_least": Text(
        "The option {name} must be at least {minimum:g}: {number}",
        "Opcja {name} musi wynosić co najmniej {minimum:g}: {number}",
    ),
    "option_must_most": Text(
        "The option {name} must be at most {maximum:g}: {number}",
        "Opcja {name} musi wynosić co najwyżej {maximum:g}: {number}",
    ),
    "option_must_integer": Text(
        "The option {name} must be an integer: {value!r}",
        "Opcja {name} musi być liczbą całkowitą: {value!r}",
    ),
    "option_must_finite_number": Text(
        "The option {name} must be a finite number: {value!r}",
        "Opcja {name} musi być skończoną liczbą: {value!r}",
    ),
    "option_needs_non_empty_text": Text(
        "The option {name} needs a non-empty text: {value!r}",
        "Opcja {name} wymaga niepustego tekstu: {value!r}",
    ),
    "option_expected": Text(
        "The option {name}: expected {expected}: {text!r}",
        "Opcja {name}: oczekiwano {expected}: {text!r}",
    ),
    "option_needs_iso_date_yyyy": Text(
        "The option {name} needs an ISO date YYYY-MM-DD: {value!r}",
        "Opcja {name} wymaga daty ISO RRRR-MM-DD: {value!r}",
    ),
    "option_needs_path": Text(
        "The option {name} needs a path: {value!r}",
        "Opcja {name} wymaga ścieżki: {value!r}",
    ),
    "invalid_value_option_allowed": Text(
        "Invalid value {text!r} of the option {name}; allowed: {choices}",
        "Nieprawidłowa wartość {text!r} opcji {name}; dozwolone: {choices}",
    ),
    "option_needs_one_values": Text(
        "The option {name} needs one of the values {choices}: {value!r}",
        "Opcja {name} wymaga jednej z wartości {choices}: {value!r}",
    ),
    "option_must_list_values": Text(
        "The option {name} must be a list of values: {value!r}",
        "Opcja {name} musi być listą wartości: {value!r}",
    ),
    "option_needs_text_values": Text(
        "The option {name} needs text values: {item!r}",
        "Opcja {name} wymaga wartości tekstowych: {item!r}",
    ),
    "option_needs_non_empty_list": Text(
        "The option {name} needs a non-empty list of values",
        "Opcja {name} wymaga niepustej listy wartości",
    ),
    "semi_annual_series_supports_only": Text(
        "A semi-annual series supports only the hydrological year",
        "Szereg półroczny obsługuje wyłącznie rok hydrologiczny",
    ),
    "obserwator_plan_1_plan_excludes": Text(
        "An obserwator-plan/1 plan excludes the options datasets, years, last_years, "
        "months, stations, start, end, pace_until, pace_min and release",
        "Plan obserwator-plan/1 wyklucza opcje datasets, years, last_years, months, "
        "stations, start, end, pace_until, pace_min i release",
    ),
    "station_codes_outside_grammar_dataset": Text(
        "Station codes outside the {short_name} grammar of the dataset {key}: "
        "{foreign}; expected {station_code_pattern}",
        "Kody stacji spoza gramatyki {short_name} zbioru {key}: {foreign}; "
        "oczekiwano {station_code_pattern}",
    ),
    "start_range_later_than_end": Text(
        "The start of the range {start} is later than its end {end}",
        "Początek zakresu {start} jest późniejszy niż koniec {end}",
    ),
    "options_command_must_mapping_name": Text(
        "The options of the command {name} must be a mapping of name → value",
        "Opcje komendy {name} muszą być mapowaniem nazwa → wartość",
    ),
    "unknown_option_command_available": Text(
        "Unknown option {key!r} of the command {name}; available: {known}",
        "Nieznana opcja {key!r} komendy {name}; dostępne: {known}",
    ),
    "missing_required_option_command": Text(
        "Missing the required option {name} ({flag}) of the command {name_2}",
        "Brak wymaganej opcji {name} ({flag}) komendy {name_2}",
    ),
    "option_command_also_needs": Text(
        "The option {key} of the command {name} also needs {missing}",
        "Opcja {key} komendy {name} wymaga także {missing}",
    ),
    "command_needs_exactly_one_group": Text(
        "The command {name} needs exactly one group of options: {first} or {second}",
        "Komenda {name} wymaga dokładnie jednej grupy opcji: {first} albo {second}",
    ),
    "plan_concerns_another_store": Text(
        "The plan concerns another store: {root}",
        "Plan dotyczy innego magazynu: {root}",
    ),
    "live_read": Text(
        "Live read {url} (no write; the freshness is known only after the download)",
        "Odczyt na żywo {url} (bez zapisu; aktualność znana dopiero po pobraniu)",
    ),
    "datasets_registry": Text(
        "Dataset registry (offline): {count}",
        "Rejestr zbiorów (offline): {count}",
    ),
    "providers_registry": Text(
        "Provider registry (offline): {count}",
        "Rejestr dostawców (offline): {count}",
    ),
    "archive_files": Text(
        "Archive files of the dataset {dataset} (offline, no download): {count}",
        "Pliki archiwów zbioru {dataset} (offline, bez pobierania): {count}",
    ),
    "read_station_catalogs": Text(
        "Read the current station catalogs of the data root {root}",
        "Odczyt bieżących katalogów stacji z katalogu danych {root}",
    ),
    "read_cell": Text(
        "Read the cell {cell} from {found}",
        "Odczyt komórki {cell} z {found}",
    ),
    "no_stored_cell": Text(
        "No stored PMAXTP cell {cell}",
        "Brak zapisanej komórki PMAXTP {cell}",
    ),
    "store_exists": Text(
        "The root already exists: {root} ({marker})",
        "Katalog już istnieje: {root} ({marker})",
    ),
    "read_only_operation": Text(
        "Read-only operation: {root}",
        "Operacja tylko do odczytu: {root}",
    ),
    "series_selection": Text(
        "{version}: stations {stations}; variables {variables}; years {years} "
        "({year_type})",
        "{version}: stacje {stations}; zmienne {variables}; lata {years} ({year_type})",
    ),
    "read_series": Text(
        "Read the series {path} (offline)",
        "Odczyt szeregu {path} (offline)",
    ),
    "commands_catalog_description": Text(
        "Description of the command catalog obserwator-commands/1 (offline)",
        "Opis katalogu komend obserwator-commands/1 (offline)",
    ),
    "pmaxtp_near": Text(
        "PMAXTP of this place is here (source: {source}): the atlas of {edition}, "
        "IMGW-PIB's answer of {date}; no request",
        "PMAXTP tego miejsca jest na miejscu (source: {source}): atlas {edition}, "
        "odpowiedź IMGW-PIB z {date}; bez żądania",
    ),
    "pmaxtp_url": Text(
        "PMAXTP API URL (offline): {pmaxtp_url}",
        "Adres API PMAXTP (offline): {pmaxtp_url}",
    ),
    "marker_will_be_created": Text(
        "The marker {store_marker} will be created in {root}",
        "Zostanie utworzony znacznik {store_marker} w {root}",
    ),
    "command_list_description": Text(
        "Command list obserwator-command-list/1 (offline)",
        "Spis komend obserwator-command-list/1 (offline)",
    ),
    "download_to_store": Text(
        "Download {url} into the store {root}",
        "Pobranie {url} do magazynu {root}",
    ),
    "download_again": Text(
        "Download {url} into the store {root}: the file is fetched again and stored "
        "as a new version or reported unchanged",
        "Pobranie {url} do magazynu {root}: plik jest pobierany ponownie i zapisany "
        "jako nowa wersja albo zgłoszony jako bez zmian",
    ),
    "old_beside_new": Text(
        "{old} is the old name of {new}: give {new} only",
        "{old} to dawna nazwa {new}: podaj tylko {new}",
    ),
    "options_exclude_each_other": Text(
        "The options {first} and {second} exclude each other",
        "Opcje {first} i {second} wykluczają się",
    ),
    "store_only_option": Text(
        "The option {name} acts on versions of a store: it is valid only with --root, "
        "not with --output-dir ({flag})",
        "Opcja {name} działa na wersjach magazynu: jest ważna tylko z --root, nie z "
        "--output-dir ({flag})",
    ),
    "not_in_store": Text(
        "The dataset {dataset} is not kept in the store (download only): use "
        "--output-dir to write plain files",
        "Zbiór {dataset} nie ma miejsca w magazynie (tylko do pobrania): użyj "
        "--output-dir, aby zapisać zwykłe pliki",
    ),
    "store_only_rule": Text(
        "store only: no output_dir, the input or the result of the command is the "
        "store",
        "tylko magazyn: bez output_dir, wejściem lub wynikiem komendy jest magazyn",
    ),
    "export_to_stdout": Text(
        "Send {what} to the standard output",
        "Wysłanie {what} na standardowe wyjście",
    ),
    "export_records": Text(
        "the export of the records of {version} ({format})",
        "eksportu rekordów {version} ({format})",
    ),
    "export_station_series": Text(
        "the export of the series of the station {station} from {path}",
        "eksportu szeregu stacji {station} z {path}",
    ),
    "export_stations": Text(
        "the export of the stations of {catalogs} ({format})",
        "eksportu stacji z {catalogs} ({format})",
    ),
    "standard_output": Text(
        "the standard output",
        "standardowe wyjście",
    ),
    "guide_what": Text(
        "the guide {format} ({language})",
        "przewodnika {format} ({language})",
    ),
    "guide_plan": Text(
        "Guide {format} ({language}) → {target}",
        "Przewodnik {format} ({language}) → {target}",
    ),
    "root_help": Text(
        "Data root (series, station catalogs, analyses); default: $OBSERWATOR_ROOT, "
        "then root in nogat.toml (section obserwator), else <data_dir>/obserwator",
        "Katalog danych (szeregi, katalogi stacji, analizy); domyślnie: "
        "$OBSERWATOR_ROOT, potem root w nogat.toml (sekcja obserwator), inaczej "
        "<data_dir>/obserwator",
    ),
    "raw_store_help": Text(
        "Raw root (downloaded archives, station sources, PMAXTP cells); default: "
        "$OBSERWATOR_RAW_ROOT, then raw_root in nogat.toml (section obserwator), "
        "else <data_dir>/obserwator-raw",
        "Katalog surowy (pobrane archiwa, źródła stacji, komórki PMAXTP); domyślnie: "
        "$OBSERWATOR_RAW_ROOT, potem raw_root w nogat.toml (sekcja obserwator), "
        "inaczej <data_dir>/obserwator-raw",
    ),
    "raw_root_help": Text(
        "Raw root the build reads and never writes; default: $OBSERWATOR_RAW_ROOT, "
        "then raw_root in nogat.toml (section obserwator), else "
        "<data_dir>/obserwator-raw",
        "Katalog surowy, który budowa czyta i nigdy nie zapisuje; domyślnie: "
        "$OBSERWATOR_RAW_ROOT, potem raw_root w nogat.toml (sekcja obserwator), "
        "inaczej <data_dir>/obserwator-raw",
    ),
    "any_root_help": Text(
        "Raw or data root, by its marker; default: the data root ($OBSERWATOR_ROOT, "
        "then root in nogat.toml (section obserwator), else <data_dir>/obserwator)",
        "Katalog surowy albo danych, według znacznika; domyślnie katalog danych "
        "($OBSERWATOR_ROOT, potem root w nogat.toml (sekcja obserwator), inaczej "
        "<data_dir>/obserwator)",
    ),
    "store_init_root_help": Text(
        "Directory of the new root; default: the default root of --kind "
        "($OBSERWATOR_RAW_ROOT or $OBSERWATOR_ROOT, else <data_dir>/obserwator-raw "
        "or <data_dir>/obserwator)",
        "Katalog do utworzenia; domyślnie: domyślny katalog rodzaju --kind "
        "($OBSERWATOR_RAW_ROOT albo $OBSERWATOR_ROOT, inaczej "
        "<data_dir>/obserwator-raw albo <data_dir>/obserwator)",
    ),
    "store_init_kind_help": Text(
        "Root kind: raw (obserwator-store.json: archives, station sources, PMAXTP) "
        "or data (obserwator-data.json: series, catalogs, analyses)",
        "Rodzaj katalogu: raw (obserwator-store.json: archiwa, źródła stacji, PMAXTP) "
        "albo data (obserwator-data.json: szeregi, katalogi, analizy)",
    ),
    "archive_dataset_help": Text(
        "Archive dataset: key, slug or legacy alias, e.g. pl.imgw.hydro_daily, "
        "hydro/dobowe or cz.chmu.hydro_daily",
        "Zbiór archiwalny: klucz, slug albo alias legacy, np. pl.imgw.hydro_daily, "
        "hydro/dobowe albo cz.chmu.hydro_daily",
    ),
    "series_dataset_help": Text(
        "Series dataset: key, slug or legacy alias, e.g. pl.imgw.hydro_daily",
        "Zbiór szeregów: klucz, slug albo alias legacy, np. pl.imgw.hydro_daily",
    ),
    "datasets_help": Text(
        "Comma-separated store datasets: key, slug or legacy alias (titles: datasets "
        "list); datasets of one kind: pl.imgw.* or cz.chmu.*; station sources "
        "(*_stations, *_now, pl.imgw.*_details) alone; captures (*_current, "
        "*_operational, cz.chmu.hydro_recent) alone",
        "Zbiory magazynu rozdzielone przecinkami: klucz, slug albo alias legacy "
        "(tytuły: datasets list); zbiory jednego rodzaju: pl.imgw.* albo cz.chmu.*; "
        "źródła stacji (*_stations, *_now, pl.imgw.*_details) osobno; zapisy "
        "(*_current, *_operational, cz.chmu.hydro_recent) osobno",
    ),
    "family_help": Text(
        "Kind: hydro, meteo or groundwater; none = every family",
        "Rodzaj: hydro, meteo albo groundwater; brak = każda rodzina",
    ),
    "years_help": Text(
        "Years: numbers or ranges, e.g. 2023-2025 or 2020,2022",
        "Roczniki: liczby lub zakresy, np. 2023-2025 albo 2020,2022",
    ),
    "release_help": Text(
        "Release of a dataset published in releases (pl.camels.release, "
        "cz.camelschmu.release), e.g. 2.2.0; default the newest supported one",
        "Wydanie zbioru publikowanego wydaniami (pl.camels.release, "
        "cz.camelschmu.release), np. 2.2.0; domyślnie najnowsze obsługiwane",
    ),
    "archive_years_help": Text(
        "Years: numbers or ranges, e.g. 2023-2025 or 2020,2022; required except for "
        "cz.chmu.meteo_daily and cz.chmu.groundwater_characteristic (not allowed "
        "there)",
        "Roczniki: liczby lub zakresy, np. 2023-2025 albo 2020,2022; wymagane poza "
        "cz.chmu.meteo_daily i cz.chmu.groundwater_characteristic (tam niedozwolone)",
    ),
    "store_years_help": Text(
        "Years: numbers or ranges, e.g. 2023-2025 or 2020,2022; required for "
        "pl.imgw.*, optional for the ČHMÚ files of a year or month "
        "(cz.chmu.hydro_daily, _hourly, cz.chmu.groundwater_daily, _weekly, _recent; "
        "none = the published years), not allowed for cz.chmu.meteo_daily and "
        "cz.chmu.groundwater_characteristic",
        "Roczniki: liczby lub zakresy, np. 2023-2025 albo 2020,2022; wymagane dla "
        "pl.imgw.*, opcjonalne dla plików ČHMÚ roku albo miesiąca "
        "(cz.chmu.hydro_daily, _hourly, cz.chmu.groundwater_daily, _weekly, _recent; "
        "brak = lata opublikowane), niedozwolone dla cz.chmu.meteo_daily i "
        "cz.chmu.groundwater_characteristic",
    ),
    "months_help": Text(
        "Comma-separated months 1–12 (default: all); pl.imgw.* datasets only",
        "Miesiące 1–12 rozdzielone przecinkami (domyślnie wszystkie); tylko zbiory "
        "pl.imgw.*",
    ),
    "params_help": Text(
        "Semi-annual parameters H, Q, T (pl.imgw.hydro_semiannual only; default: all)",
        "Parametry półroczne H, Q, T (tylko pl.imgw.hydro_semiannual; domyślnie "
        "wszystkie)",
    ),
    "output_dir_help": Text(
        "Directory of plain files, no metadata, named like the files in the store "
        "(created when missing; excludes root)",
        "Katalog zwykłych plików, bez metadanych, nazwanych jak pliki w magazynie "
        "(tworzony, gdy go brak; wyklucza root)",
    ),
    "force_help": Text(
        "Replace existing files of the output directory; a store version is never "
        "overwritten",
        "Zastąp istniejące pliki katalogu wyjściowego; wersji w magazynie nigdy nie "
        "nadpisuje",
    ),
    "station_option_help": Text(
        "Station code (9 digits of IMGW-PIB or a WIGOS identifier), also as "
        "<provider>:<code>, e.g. IMGW:149180010",
        "Kod stacji (9 cyfr IMGW-PIB albo identyfikator WIGOS), także jako "
        "<dostawca>:<kod>, np. IMGW:149180010",
    ),
    "stations_help": Text(
        "Comma-separated station codes (9 digits of IMGW-PIB or WIGOS identifiers), "
        "each also as <provider>:<code>",
        "Kody stacji (9 cyfr IMGW-PIB albo identyfikatory WIGOS) rozdzielone "
        "przecinkami, każdy także jako <dostawca>:<kod>",
    ),
    "archive_stations_help": Text(
        "Comma-separated station codes: ČHMÚ WIGOS identifiers (e.g. "
        "0-203-1-001000) for cz.chmu.* datasets, none for every station the "
        "dataset's listing names (required for cz.chmu.meteo_daily and in plain "
        "mode); 9-digit IMGW-PIB codes for the per-station synop archives of "
        "IMGW-PIB; not allowed for other pl.imgw.* datasets",
        "Kody stacji rozdzielone przecinkami: identyfikatory WIGOS ČHMÚ (np. "
        "0-203-1-001000) dla zbiorów cz.chmu.*, brak oznacza każdą stację z "
        "listingu zbioru (wymagane dla cz.chmu.meteo_daily i w trybie zwykłych "
        "plików); 9-cyfrowe kody IMGW-PIB dla archiwów synop IMGW-PIB "
        "publikowanych osobno dla każdej stacji; niedozwolone dla innych zbiorów "
        "pl.imgw.*",
    ),
    "provider_help": Text(
        "Data provider, an id of datasets providers (e.g. IMGW for IMGW-PIB, CHMU for "
        "ČHMÚ, PIG for PIG-PIB); none = all providers",
        "Dostawca danych, identyfikator z datasets providers (np. IMGW dla IMGW-PIB, "
        "CHMU dla ČHMÚ, PIG dla PIG-PIB); brak = wszyscy dostawcy",
    ),
    "variables_help": Text(
        "Comma-separated dataset variables, e.g. H,Q (default: all)",
        "Zmienne zbioru rozdzielone przecinkami, np. H,Q (domyślnie wszystkie)",
    ),
    "year_type_help": Text(
        "Year type: hydrological (November–October) or calendar; default from "
        "series.json",
        "Rodzaj roku: hydrological (XI–X) albo calendar; domyślnie według series.json",
    ),
    "export_year_type_help": Text(
        "What the column year counts: hydrological (November–October) or calendar "
        "years; both leaves the column out. Default from series.json, both from 4.0.0",
        "Które lata podaje kolumna year: hydrological (XI–X) albo calendar; both ją "
        "pomija. Domyślnie według series.json, od 4.0.0 both",
    ),
    "start_help": Text(
        "First day of the record range (ISO YYYY-MM-DD, inclusive)",
        "Pierwszy dzień zakresu rekordów (ISO RRRR-MM-DD, włącznie)",
    ),
    "end_help": Text(
        "Last day of the record range (ISO YYYY-MM-DD, inclusive)",
        "Ostatni dzień zakresu rekordów (ISO RRRR-MM-DD, włącznie)",
    ),
    "latitude_help": Text(
        "WGS84 latitude of the point (49.0–55.0)",
        "Szerokość geograficzna punktu WGS84 (49,0–55,0)",
    ),
    "longitude_help": Text(
        "WGS84 longitude of the point (14.0–24.5)",
        "Długość geograficzna punktu WGS84 (14,0–24,5)",
    ),
    "method_help": Text(
        "PMAXTP method: POT or AMP",
        "Metoda PMAXTP: POT albo AMP",
    ),
    "ind_x_help": Text(
        "X index of the PMAXTP grid cell (together with --ind-y)",
        "Indeks X komórki siatki PMAXTP (razem z --ind-y)",
    ),
    "ind_y_help": Text(
        "Y index of the PMAXTP grid cell (together with --ind-x)",
        "Indeks Y komórki siatki PMAXTP (razem z --ind-x)",
    ),
    "series_version_help": Text(
        "Series version: version directory, series.json or sidecar; absolute or "
        "relative to root (instead of dataset)",
        "Wersja szeregu: katalog wersji, series.json albo sidecar; bezwzględna albo "
        "względna do root (zamiast dataset)",
    ),
    "series_root_help": Text(
        "Data root: base of a relative version or root of the current version of "
        "the dataset (with dataset)",
        "Katalog danych: podstawa względnej wersji albo katalog bieżącej wersji "
        "zbioru (z dataset)",
    ),
    "output_help": Text(
        "The one file to write the result to, no metadata (its directory is created "
        "when missing; default: standard output)",
        "Jedyny plik, do którego zapisać wynik, bez metadanych (katalog jest "
        "tworzony, gdy go brak; domyślnie standardowe wyjście)",
    ),
    "export_force_help": Text(
        "Replace the output file when it exists (without it an existing file is a "
        "conflict); needs output",
        "Zastąp plik wyjścia, gdy istnieje (bez tego istniejący plik to konflikt); "
        "wymaga output",
    ),
    "plan_file_help": Text(
        "File to write the obserwator-plan/1 plan to, outside the store",
        "Plik planu obserwator-plan/1 do zapisania poza magazynem",
    ),
    "language_help": Text(
        "Language of the descriptions: en (default) or pl (REST: by Accept-Language; "
        "CLI without --json: OBSERWATOR_LANG)",
        "Język opisów: en (domyślnie) albo pl (REST: według Accept-Language; CLI bez "
        "--json: OBSERWATOR_LANG)",
    ),
    "limit_help": Text(
        "Page size",
        "Rozmiar strony",
    ),
    "cursor_help": Text(
        "Page to read: page.next_cursor of the previous page (opaque)",
        "Strona do odczytu: page.next_cursor poprzedniej strony (nieprzezroczysty)",
    ),
    "commands_guide_description": Text(
        "Generate AGENTS.md, llms.txt or a block for another AGENTS.md. It is rendered "
        "in Polish or English from the command catalog and the registries.",
        "Wygeneruj AGENTS.md, llms.txt albo blok do innego AGENTS.md. Powstaje po "
        "polsku albo angielsku z katalogu komend i rejestrów.",
    ),
    "datasets_list_description": Text(
        "List the datasets of the registry. Each gives its key, provider, variables "
        "and first year.",
        "Wypisz zbiory z rejestru. Każdy podaje klucz, dostawcę, zmienne i pierwszy "
        "rocznik.",
    ),
    "datasets_files_description": Text(
        "List the source files of a dataset for given years or stations. Offline, no "
        "download.",
        "Wypisz pliki źródłowe zbioru dla wybranych roczników albo stacji. Offline, "
        "bez pobierania.",
    ),
    "datasets_download_description": Text(
        "Download the source files of a dataset. "
        "Plain files (--output-dir) are named like the provider's server paths, an "
        "existing one needs --force; --root stores versions, the only files series "
        "build reads.",
        "Pobierz pliki źródłowe zbioru. Zwykłe "
        "pliki (--output-dir) mają nazwy jak ścieżki serwera dostawcy, istniejący "
        "plik wymaga --force; --root zapisuje wersje i tylko je czyta series build.",
    ),
    "datasets_providers_description": Text(
        "List the data providers. Each gives its country, license, station code "
        "pattern and datasets.",
        "Wypisz dostawców danych. Każdy podaje kraj, licencję, wzorzec kodów stacji "
        "i zbiory.",
    ),
    "stations_find_description": Text(
        "Find stations by name, river, code prefix or area. It searches the station "
        "lists of the providers, live, or the station catalogs of a data root.",
        "Znajdź stacje po nazwie, rzece, prefiksie kodu albo obszarze. Przeszukuje "
        "listy stacji dostawców na żywo albo katalogi stacji katalogu danych.",
    ),
    "stations_read_description": Text(
        "Read the card of one station. Its catalog entry, the current series and "
        "profiles that hold it with the coverage of each variable, and the lines of "
        "each part.",
        "Odczytaj kartę jednej stacji. Jej wpis w katalogu, bieżące szeregi i profile, "
        "w których jest, z pokryciem każdej zmiennej, oraz linie każdej części.",
    ),
    "stations_export_description": Text(
        "Export the stations of the current catalogs as GeoJSON or CSV. Each "
        "station names the current series that hold it, but no hourly one and none "
        "set private: stations read names these.",
        "Wyeksportuj stacje bieżących katalogów jako GeoJSON albo CSV. Każda stacja "
        "podaje bieżące szeregi, w których jest, bez godzinowych i prywatnych: te "
        "podaje stations read.",
    ),
    "stations_export_series_help": Text(
        "Name the current series that hold each station, none hourly or private "
        "(--no-series leaves all out)",
        "Podaj bieżące szeregi, w których jest każda stacja, bez godzinowych i "
        "prywatnych (--no-series pomija wszystkie)",
    ),
    "stations_export_format_help": Text(
        "Export format: geojson or csv",
        "Format eksportu: geojson albo csv",
    ),
    "stations_find_rule_1": Text(
        "root is required with source=store and not allowed with source=live",
        "root jest wymagany przy source=store i niedozwolony przy source=live",
    ),
    "stations_find_rule_2": Text(
        "source=store without provider skips the providers without a station "
        "catalog; with an explicit provider a missing catalog is a not_found error",
        "source=store bez provider pomija dostawców bez katalogu stacji; przy jawnym "
        "provider brak katalogu to błąd not_found",
    ),
    "stations_find_rule_3": Text(
        "bbox is west,south,east,north in WGS84 degrees, bounds included; a station "
        "without coordinates (live: an IMGW-PIB station absent from the current-data "
        "API; store: a catalog station with geometry null) is left out of an area search",
        "bbox to zachód,południe,wschód,północ w stopniach WGS84, granice włącznie; "
        "stacja bez współrzędnych (live: stacja IMGW-PIB nieobecna w API danych "
        "bieżących; store: stacja katalogu z geometry null) jest pomijana w "
        "wyszukiwaniu po obszarze",
    ),
    "current_read_description": Text(
        "Read the current values of a provider's stations. A document "
        "obserwator-current/1 with one row per station and variable with a value: its value, unit, time, flag and "
        "tier. It reads IMGW-PIB's current-data API, ČHMÚ's now files, PIG-PIB's "
        "automatic groundwater points and Gdańskie Wody's hourly values (with its key).",
        "Odczytaj bieżące wartości stacji dostawcy. Dokument obserwator-current/1, "
        "jeden wiersz na stację i zmienną z wartością: jej wartość, jednostka, czas, flaga i poziom "
        "danych. Czyta API danych bieżących IMGW-PIB, pliki now ČHMÚ, automatyczne "
        "punkty wód podziemnych PIG-PIB i godzinowe wartości Gdańskich Wód (z jego "
        "kluczem).",
    ),
    "current_read_provider_help": Text(
        "Provider of the current values, an ID of datasets providers: IMGW, CHMU, "
        "GDANSKIEWODY or PIG",
        "Dostawca wartości bieżących, identyfikator z datasets providers: IMGW, CHMU, "
        "GDANSKIEWODY albo PIG",
    ),
    "current_read_kind_help": Text(
        "Kind of station: hydro, meteo or groundwater, one the provider has",
        "Rodzaj stacji: hydro, meteo albo groundwater, jeden z rodzajów dostawcy",
    ),
    "current_read_station_help": Text(
        "One station's code, of the provider's station_code_pattern (datasets "
        "providers); none = all its stations",
        "Kod jednej stacji, według station_code_pattern dostawcy (datasets providers); "
        "brak = wszystkie jego stacje",
    ),
    "current_read_variables_help": Text(
        "Comma-separated variables of the registry (variables list), e.g. H,Q "
        "(default: all the provider gives of the kind)",
        "Zmienne rejestru rozdzielone przecinkami (variables list), np. H,Q "
        "(domyślnie wszystkie, które dostawca podaje dla rodzaju)",
    ),
    "current_read_rule_kind": Text(
        "kind one of the provider's: IMGW hydro, meteo; CHMU hydro, meteo; "
        "GDANSKIEWODY hydro, meteo; PIG groundwater; variables only of that provider "
        "and kind",
        "kind jeden z rodzajów dostawcy: IMGW hydro, meteo; CHMU hydro, meteo; "
        "GDANSKIEWODY hydro, meteo; PIG groundwater; variables wyłącznie tego dostawcy "
        "i rodzaju",
    ),
    "current_read_rule_station": Text(
        "station of the provider's grammar; CHMU meteo needs one station (its now "
        "files are read station by station)",
        "station według gramatyki dostawcy; CHMU meteo wymaga jednej stacji (jego "
        "pliki now czyta się stacja po stacji)",
    ),
    "variables_list_description": Text(
        "List the registry of variables. Each gives its unit "
        "as the files write it, its UCUM code, its CF standard name where one fits, "
        "the kinds of station, a label, a definition and each provider's own codes.",
        "Wypisz rejestr zmiennych. Każda podaje jednostkę, "
        "jak zapisują ją pliki, kod UCUM, nazwę standardową CF, gdzie pasuje, rodzaje "
        "stacji, nazwę, definicję i własne kody każdego dostawcy.",
    ),
    "variables_registry": Text(
        "Variable registry (offline): {count}",
        "Rejestr zmiennych (offline): {count}",
    ),
    "current_hydro_description": Text(
        "Fetch current hydrological data from the IMGW API.",
        "Pobierz bieżące dane hydrologiczne z API IMGW.",
    ),
    "current_meteo_description": Text(
        "Fetch current meteorological data from the IMGW API.",
        "Pobierz bieżące dane meteorologiczne z API IMGW.",
    ),
    "current_synop_description": Text(
        "Fetch current synoptic data from the IMGW API.",
        "Pobierz bieżące dane synoptyczne z API IMGW.",
    ),
    "current_warnings_description": Text(
        "Fetch the current IMGW hydrological and meteorological warnings.",
        "Pobierz bieżące ostrzeżenia hydrologiczne i meteorologiczne IMGW.",
    ),
    "current_hydro_states_description": Text(
        "Fetch the water states of the stations of hydro.imgw.pl's map.",
        "Pobierz stany wód stacji z mapy hydro.imgw.pl.",
    ),
    "current_poll_description": Text(
        "Poll the sources of current data into the capture spool. Each source is asked "
        "once and its answer kept; the spool lies in state_dir, never in a root; store "
        "sync seals each closed UTC day of it into one version. The deployment's timer "
        "runs it hourly.",
        "Zapisz w buforze odpowiedzi źródeł danych bieżących. Każde źródło jest "
        "odpytywane raz, a jego odpowiedź zachowana; bufor leży w state_dir, nigdy w "
        "magazynie; store sync zamyka każdą zakończoną dobę UTC bufora w jedną wersję. "
        "Timer wdrożenia uruchamia go co godzinę.",
    ),
    "current_poll_rule": Text(
        "a source asked less than its declared interval ago (less a tenth) is skipped "
        "without a request",
        "źródło odpytane wcześniej niż przed zadeklarowanym odstępem (pomniejszonym o "
        "jedną dziesiątą) jest pomijane bez zapytania",
    ),
    "pmaxtp_fetch_description": Text(
        "Fetch the PMAXTP maximum precipitation of a point. It comes from the raw "
        "root, else an answer kept for 30 days, else IMGW-PIB (source, fetched_at); "
        "pmaxtp sync always asks IMGW-PIB. data.ks holds the depths (quantiles) [mm] "
        "by duration [min] and probability of exceedance [%], data.sg their upper "
        "confidence bounds and data.rb their estimation errors.",
        "Pobierz opady maksymalne PMAXTP dla punktu. Pochodzą z katalogu surowego, "
        "inaczej z odpowiedzi zachowanej na 30 dni, inaczej z IMGW-PIB (source, "
        "fetched_at); pmaxtp sync zawsze pyta IMGW-PIB. data.ks zawiera wysokości "
        "(kwantyle) [mm] według czasu trwania [min] i prawdopodobieństwa przewyższenia "
        "[%], data.sg ich górne granice ufności, a data.rb błędy ich oszacowania.",
    ),
    "pmaxtp_url_description": Text(
        "Build the PMAXTP API URL of a point. Offline, without downloading.",
        "Zbuduj adres URL API PMAXTP dla punktu. Offline, bez pobierania.",
    ),
    "pmaxtp_check_description": Text(
        "Check the PMAXTP cell in the raw root. Nothing is downloaded.",
        "Sprawdź komórkę PMAXTP w katalogu surowym. Bez pobierania.",
    ),
    "pmaxtp_sync_description": Text(
        "Download the PMAXTP cell of a point. Into the raw root, or as plain files "
        "(--output-dir): cell.json and response.json.",
        "Pobierz komórkę PMAXTP punktu. Do katalogu surowego albo jako zwykłe pliki "
        "(--output-dir): cell.json i response.json.",
    ),
    "pmaxtp_read_description": Text(
        "Read a saved PMAXTP cell from the raw root. It works offline.",
        "Odczytaj komórkę PMAXTP z katalogu surowego. Działa offline.",
    ),
    "store_init_description": Text(
        "Create a raw root or, with --kind data, a data root. Its marker is "
        "obserwator-store.json or obserwator-data.json; the trees of its kind already "
        "in the directory (a split store) are verified first.",
        "Utwórz katalog surowy lub, z --kind data, katalog danych. Jego znacznik to "
        "obserwator-store.json albo obserwator-data.json; drzewa jego rodzaju obecne "
        "już w katalogu (podzielony magazyn) są najpierw sprawdzane.",
    ),
    "store_info_description": Text(
        "Show the state of a raw or data root. Also the supported contracts. Offline, "
        "without writing.",
        "Pokaż stan katalogu surowego lub danych. Także obsługiwane kontrakty. "
        "Offline, bez zapisu.",
    ),
    "store_versions_description": Text(
        "List the current versions of a raw or data root. The one each dataset serves "
        "now; a sub-daily dataset has one version per month, an "
        "archive dataset one per file. Offline, without writing.",
        "Wypisz bieżące wersje katalogu surowego lub danych. Ta, którą każdy zbiór "
        "podaje teraz; zbiór o kroku krótszym niż doba ma jedną wersję "
        "na miesiąc, zbiór archiwów jedną na plik. Offline, bez zapisu.",
    ),
    "store_list_description": Text(
        "List what a raw or data root holds. Every stored version, with its problems. "
        "Offline, without writing.",
        "Wypisz zawartość katalogu surowego lub danych. Każda zapisana wersja, z jej "
        "problemami. Offline, bez zapisu.",
    ),
    "store_check_description": Text(
        "Check the freshness of the dataset archives. Nothing is downloaded. "
        "Sources: listing and HEAD (IMGW-PIB), the datastore's listing (IMGW-PIB's "
        "telemetry), the server listing alone (ČHMÚ); station lists by HEAD, station "
        "metadata without a signal are always downloaded by store sync; the captures "
        "(*_current, *_operational, cz.chmu.hydro_recent) are checked offline "
        "against the capture spool, the closed UTC days from --start to --end when "
        "given.",
        "Sprawdź aktualność archiwów zbiorów. Bez pobierania danych. Źródła: listing "
        "i HEAD (IMGW-PIB), listing magazynu danych (telemetria IMGW-PIB), sam "
        "listing serwera (ČHMÚ); listy stacji przez HEAD, metadane stacji bez "
        "sygnału store sync pobiera zawsze; zapisy (*_current, *_operational, "
        "cz.chmu.hydro_recent) sprawdza offline względem bufora zapisów, a podane "
        "--start i --end wybierają zakończone doby UTC.",
    ),
    "store_check_rule_1": Text(
        "plan written only outside the store, in an existing directory",
        "plan zapisywany wyłącznie poza magazynem, w istniejącym katalogu",
    ),
    "store_check_rule_days": Text(
        "start and end only with capture datasets: closed UTC days, start not later "
        "than end",
        "start i end wyłącznie ze zbiorami zapisów: zakończone doby UTC, start nie "
        "później niż end",
    ),
    "store_check_start_help": Text(
        "Capture datasets: the first closed UTC day of the spool checked (ISO "
        "YYYY-MM-DD; default none, every closed day)",
        "Zbiory zapisów: pierwsza zakończona doba UTC sprawdzanego bufora (ISO "
        "RRRR-MM-DD; domyślnie brak, każda zakończona doba)",
    ),
    "store_check_end_help": Text(
        "Capture datasets: the last closed UTC day of the spool checked (ISO "
        "YYYY-MM-DD; default none, every closed day)",
        "Zbiory zapisów: ostatnia zakończona doba UTC sprawdzanego bufora (ISO "
        "RRRR-MM-DD; domyślnie brak, każda zakończona doba)",
    ),
    "store_sync_description": Text(
        "Download new or missing archives into the raw root. By plan or by datasets "
        "and stations, it writes raw data only (archives, station lists, station "
        "metadata, the captures: each closed UTC day of the capture spool, those "
        "from --start to --end when given, sealed into one version); series build "
        "and stations build build from them. A provider's station lists may come in "
        "the same call as its datasets: the lists first. With --pace-min or "
        "--pace-until it first harvests the UTC days from --start to --end of "
        "pl.imgw.hydro_operational or cz.chmu.hydro_recent at its source (by "
        "default from the day after the last whole harvest the raw root records to "
        "the last closed day), paced over those minutes or until that local time, "
        "and seals today's day too, recording the harvest beside its answers. One "
        "run at a time seals captures: a second waits up to 10 minutes for the "
        "lock, then fails with conflict. With --output-dir it writes the selected "
        "archives as plain files (no plan).",
        "Pobierz nowe lub brakujące archiwa do katalogu surowego. Według planu albo "
        "wyboru zbiorów i stacji zapisuje wyłącznie dane surowe (archiwa, listy i "
        "metadane stacji, zapisy: każdą zakończoną dobę UTC bufora zapisów, z "
        "--start i --end tylko z tego zakresu, zamkniętą w jedną wersję); series "
        "build i stations build budują z nich. Listy stacji dostawcy mogą przyjść w "
        "tym samym wywołaniu co jego zbiory: najpierw listy. Z --pace-min albo "
        "--pace-until najpierw pobiera u źródła doby UTC od --start do --end zbioru "
        "pl.imgw.hydro_operational albo cz.chmu.hydro_recent (domyślnie od doby po "
        "ostatnim pełnym poborze zapisanym w katalogu surowym do ostatniej "
        "zakończonej doby), z odstępami w ciągu tylu minut albo do podanej godziny "
        "lokalnej, i zamyka też dobę dzisiejszą, zapisując pobór obok jego "
        "odpowiedzi. Zapisy zamyka naraz jeden przebieg: drugi czeka na blokadę do "
        "10 minut, potem kończy się błędem conflict. Z --output-dir zapisuje "
        "wybrane archiwa jako zwykłe pliki (bez planu).",
    ),
    "store_sync_rule_1": Text(
        "plan excludes datasets, years, last_years, months, stations, start, end, "
        "pace_until, pace_min and release",
        "plan wyklucza datasets, years, last_years, months, stations, start, end, "
        "pace_until, pace_min i release",
    ),
    "store_sync_rule_2": Text(
        "pace_min or pace_until only with one dataset of "
        "pl.imgw.hydro_operational, cz.chmu.hydro_recent, "
        "pl.pig.groundwater_operational and pl.pig.groundwater_logger, alone; "
        "stations optional there (none = every station of the provider's list, the "
        "harvest the next one starts from), years and months not allowed",
        "pace_min albo pace_until wyłącznie z jednym zbiorem spośród "
        "pl.imgw.hydro_operational, cz.chmu.hydro_recent, "
        "pl.pig.groundwater_operational i pl.pig.groundwater_logger, osobno; "
        "stations tam opcjonalne (brak = każda stacja z listy dostawcy, pobór, od "
        "którego zaczyna następny), years i months niedozwolone",
    ),
    "store_sync_rule_days": Text(
        "start and end only with capture datasets: closed UTC days, start not later "
        "than end; with pace_min or pace_until start at most 40 days before "
        "today, but of a dataset asked by watermark (pl.pig.groundwater_operational, "
        "pl.pig.groundwater_logger) any day, without end or stations",
        "start i end wyłącznie ze zbiorami zapisów: zakończone doby UTC, start nie "
        "później niż end; z pace_min albo pace_until start najwyżej 40 dni przed "
        "dniem dzisiejszym, a dla zbioru pobieranego od ostatniego wiersza "
        "(pl.pig.groundwater_operational, pl.pig.groundwater_logger) dowolny dzień, bez "
        "end i stations",
    ),
    "store_rule_sources": Text(
        "station lists and station metadata alone or with the datasets of one kind "
        "of their own provider, never with captures; years, last_years, months and "
        "stations select the datasets",
        "listy i metadane stacji osobno albo ze zbiorami jednego rodzaju, nigdy z "
        "zapisami ani ze zbiorami innego dostawcy; years, last_years, months i "
        "stations wybierają zbiory",
    ),
    "store_sync_start_help": Text(
        "Capture datasets: the first closed UTC day of the spool sealed and, with "
        "--pace-min or --pace-until, of the harvest (ISO YYYY-MM-DD, at most 40 "
        "days back); without it every closed day is sealed and the harvest starts "
        "the day after the last whole harvest the raw root records (--end without "
        "one). Of pl.pig.groundwater_operational and pl.pig.groundwater_logger, with "
        "--pace-min or --pace-until: fill the rows older than the oldest one held back "
        "to this day, however far, as long as that time lasts; the next run goes on",
        "Zbiory zapisów: pierwsza zakończona doba UTC zamykanego bufora, a z "
        "--pace-min albo --pace-until poboru (ISO RRRR-MM-DD, najwyżej 40 dni "
        "wstecz); bez niej zamykana jest każda zakończona doba, a pobór zaczyna się "
        "od doby po ostatnim pełnym poborze zapisanym w katalogu surowym (bez niego "
        "od --end). Dla pl.pig.groundwater_operational i pl.pig.groundwater_logger, z "
        "--pace-min albo --pace-until: uzupełnij wiersze starsze od najstarszego "
        "zapisanego aż do tej doby, jak dawnej, dopóki trwa ten czas; następny "
        "przebieg idzie dalej",
    ),
    "store_sync_end_help": Text(
        "Capture datasets: the last closed UTC day of the spool sealed and, with "
        "--pace-min or --pace-until, of the harvest (ISO YYYY-MM-DD); without it "
        "every closed day is sealed and the harvest ends with the last closed day",
        "Zbiory zapisów: ostatnia zakończona doba UTC zamykanego bufora, a z "
        "--pace-min albo --pace-until poboru (ISO RRRR-MM-DD); bez niej "
        "zamykana jest każda zakończona doba, a pobór kończy się na ostatniej "
        "zakończonej dobie",
    ),
    "store_sync_pace_until_help": Text(
        "Harvest first: ask the source for the UTC days of --start and --end (by "
        "default since the last whole harvest), the requests spread evenly until "
        "this local time HH:MM, at least the provider's floor apart (5 s by default; "
        "a time already passed gives the floor), then seal the spool with today's "
        "day",
        "Najpierw pobór: zapytaj źródło o doby UTC z --start i --end (domyślnie od "
        "ostatniego pełnego poboru), zapytania rozłożone równo do tej godziny "
        "lokalnej GG:MM, co najmniej co minimalny odstęp dostawcy (domyślnie 5 s; "
        "godzina już miniona daje ten odstęp), potem zamknij bufor razem z dobą "
        "dzisiejszą",
    ),
    "store_sync_pace_minutes_help": Text(
        "Harvest first, as --pace-until, the requests spread evenly over this many "
        "minutes from the start (0 to 1440; the end may fall on the next day; 0 "
        "gives the provider's floor)",
        "Najpierw pobór, jak z --pace-until, zapytania rozłożone równo w ciągu tylu "
        "minut od startu (0 do 1440; koniec może przypaść na następny dzień; 0 daje "
        "minimalny odstęp dostawcy)",
    ),
    "last_years_help": Text(
        "In place of --years: this calendar year (UTC) and the years before it, "
        "this many in all (2: this year and the last), so a scheduled call names no "
        "year that goes stale",
        "Zamiast --years: bieżący rok kalendarzowy (UTC) i lata przed nim, łącznie "
        "tyle (2: ten rok i poprzedni), aby wywołanie z harmonogramu nie wskazywało "
        "roku, który się zestarzeje",
    ),
    "dns_wait_minutes_help": Text(
        "Wait up to this many minutes (0 to 60) for the hosts of the sources to "
        "resolve before the first request, asking every 10 s; then run either way "
        "(a run started at boot before the network)",
        "Czekaj do tylu minut (0 do 60), aż nazwy hostów źródeł dadzą się rozwiązać "
        "przed pierwszym zapytaniem, pytając co 10 s; potem działaj tak czy inaczej "
        "(przebieg uruchomiony przy starcie przed siecią)",
    ),
    "stations_build_description": Text(
        "Build and store the station catalog of one provider. Offline: it reads the "
        "station lists and metadata that store sync stored in the raw root and writes "
        "stations.geojson into the data root. What a root holds is listed by store list.",
        "Zbuduj i zapisz katalog stacji jednego dostawcy. Offline: czyta listy i "
        "metadane stacji zapisane przez store sync w katalogu surowym i zapisuje "
        "stations.geojson w katalogu danych. Zawartość katalogu wypisuje store list.",
    ),
    "store_import_description": Text(
        "Import the files of a provider fed by files. Offline: each file its provider "
        "file names goes into the raw root as it came, then its series and its catalog "
        "are built into the data root. With staging instead, a provider's interim "
        "capture (PIG-PIB) goes into the raw root, each run as the store would "
        "have kept it that day.",
        "Zaimportuj pliki dostawcy zasilanego plikami. Offline: każdy plik wskazany w "
        "jego pliku dostawcy trafia do katalogu surowego taki, jaki przyszedł, a potem "
        "jego szeregi i katalog stacji są budowane w katalogu danych. Z opcją staging "
        "do katalogu surowego trafia zamiast tego przechwytywanie tymczasowe dostawcy "
        "(PIG-PIB), każdy przebieg tak, jak magazyn zachowałby go tego dnia.",
    ),
    "store_export_description": Text(
        "Export the records of one archive version as CSV or JSONL. Offline, SHA-256 "
        "verified.",
        "Wyeksportuj rekordy jednej wersji archiwum jako CSV albo JSONL. Offline, z "
        "weryfikacją SHA-256.",
    ),
    "series_build_description": Text(
        "Build the Parquet series of a dataset from the raw root. It reads the "
        "current archives, the series go into the data root; stations or years "
        "build a subset, start and end the months of an hourly series.",
        "Zbuduj szereg Parquet zbioru z katalogu surowego. Czyta bieżące archiwa, "
        "szeregi trafiają do katalogu danych; stations albo years budują podzbiór, "
        "start i end miesiące szeregu godzinowego.",
    ),
    "series_build_stations_help": Text(
        "Build only these stations: comma-separated codes of the dataset's provider "
        "(default: every station); a subset",
        "Zbuduj tylko te stacje: kody dostawcy zbioru rozdzielone przecinkami "
        "(domyślnie wszystkie stacje); podzbiór",
    ),
    "series_build_years_help": Text(
        "Build only these years: numbers or ranges, e.g. 2020-2025, hydrological "
        "years of the pl.imgw.hydro_* datasets, else calendar years (default: every "
        "year); a subset",
        "Zbuduj tylko te lata: liczby lub zakresy, np. 2020-2025, lata hydrologiczne "
        "zbiorów pl.imgw.hydro_*, inaczej kalendarzowe (domyślnie wszystkie lata); "
        "podzbiór",
    ),
    "series_build_start_help": Text(
        "First day of the months to build of an hourly series (ISO YYYY-MM-DD; its "
        "whole month; default: from the first month an input holds)",
        "Pierwszy dzień miesięcy szeregu godzinowego do zbudowania (ISO RRRR-MM-DD; "
        "cały jego miesiąc; domyślnie od pierwszego miesiąca wejść)",
    ),
    "series_build_end_help": Text(
        "Last day of the months to build of an hourly series (ISO YYYY-MM-DD; its "
        "whole month; default: to the last month an input holds)",
        "Ostatni dzień miesięcy szeregu godzinowego do zbudowania (ISO RRRR-MM-DD; "
        "cały jego miesiąc; domyślnie do ostatniego miesiąca wejść)",
    ),
    "series_build_rule_subset": Text(
        "stations or years build a subset, recorded as subset in series.json and as "
        "the request of its sidecar; a data root holding the full series of the "
        "dataset refuses a subset (conflict, full_series): build it into another root",
        "stations albo years budują podzbiór, zapisany jako subset w series.json i "
        "jako request jego sidecara; katalog danych z pełnym szeregiem zbioru odrzuca "
        "podzbiór (conflict, full_series): zbuduj go w innym katalogu",
    ),
    "series_build_rule_months": Text(
        "an hourly series (pl.imgw.hydro_subdaily, cz.chmu.hydro_subdaily) is built "
        "per calendar month, one version each: start and end choose the months "
        "they touch, each reported (a month whose inputs hold no value fails); "
        "without both, every month an input holds; stations and years are refused "
        "for it (monthly), start and end for any other dataset (not_monthly)",
        "szereg godzinowy (pl.imgw.hydro_subdaily, cz.chmu.hydro_subdaily) buduje "
        "się w miesiącach kalendarzowych, po jednej wersji: start i end wybierają "
        "miesiące, których dotyczą, każdy w raporcie (miesiąc bez wartości wejść "
        "kończy się błędem); bez obu każdy miesiąc z wejść; stations i years są "
        "dla niego odrzucane (monthly), start i end dla innych zbiorów "
        "(not_monthly)",
    ),
    "series_select_description": Text(
        "Select stations, variables and years of the current series. Nothing is written.",
        "Wybierz stacje, zmienne i lata z bieżącego szeregu. Nic nie zapisuje.",
    ),
    "series_select_rule_1": Text(
        "stations and years only of the current series",
        "stacje i roczniki wyłącznie z bieżącego szeregu",
    ),
    "series_select_rule_2": Text(
        "stations codes in the grammar of the dataset's provider (IMGW-PIB: 9 "
        "digits, ČHMÚ: a WIGOS identifier)",
        "kody stations według gramatyki dostawcy zbioru (IMGW-PIB: 9 cyfr, ČHMÚ: "
        "identyfikator WIGOS)",
    ),
    "series_read_description": Text(
        "Read the values and flags of one station's series.",
        "Odczytaj wartości i flagi szeregu stacji.",
    ),
    "series_summary_description": Text(
        "Show the coverage of stations and variables of a series. It reads "
        "series.json and needs no pyarrow.",
        "Pokaż pokrycie stacji i zmiennych szeregu. Czyta spis series.json i nie "
        "wymaga pyarrow.",
    ),
    "series_export_description": Text(
        "Export one station's series as CSV, JSON or Parquet. The provider's "
        "attribution goes with it.",
        "Wyeksportuj szereg stacji jako CSV, JSON albo Parquet. Atrybucja dostawcy "
        "idzie razem z nim.",
    ),
    "series_export_rule_parquet": Text(
        "format=parquet needs output; REST answers every format as an attachment",
        "format=parquet wymaga output; REST zwraca każdy format jako załącznik",
    ),
    "series_subdaily_description": Text(
        "Read the hours of one hydrological station up to now. The stored hourly series "
        "with the tier of each hour, then the hours after it, asked of the provider now "
        "(series read gives the stored ones only).",
        "Odczytaj godziny jednej stacji hydrologicznej aż do teraz. Zapisany szereg "
        "godzinowy z klasą każdej godziny, potem godziny po nim, pobrane teraz od "
        "dostawcy (series read daje tylko zapisane).",
    ),
    "subdaily_start_help": Text(
        "First UTC day (default: every stored hour)",
        "Pierwszy dzień UTC (domyślnie każda zapisana godzina)",
    ),
    "subdaily_rule_live": Text(
        "a provider that does not answer leaves the stored hours and its error in live",
        "gdy dostawca nie odpowiada, zostają zapisane godziny i jego błąd w live",
    ),
    "store_info_contents_help": Text(
        "Also the versions a data root serves now, with their numbers of stations",
        "Także wersje, które katalog danych udostępnia teraz, z liczbami stacji",
    ),
    "instance_area_description": Text(
        "Read the area of the operator's instance. A GeoJSON Feature of the polygon that "
        "nogat.toml names; not_found without one.",
        "Odczytaj obszar instancji operatora. Feature GeoJSON z wielokątem wskazanym w "
        "nogat.toml; not_found bez niego.",
    ),
    "group_instance": Text(
        "Instance: the operator's settings", "Instancja: ustawienia operatora"
    ),
    "series_handoff_description": Text(
        "Hand a station's flow or level over to Hydrolog. A nogat-handoff/1 document "
        "around hydrolog-series/1: the days of the hydrological years chosen, or the "
        "annual maxima an analysis used, with its result.",
        "Przekaż przepływ albo stan stacji do Hydrologa. Dokument nogat-handoff/1 z "
        "szeregiem hydrolog-series/1: dni wybranych lat hydrologicznych albo maksima "
        "roczne użyte przez analizę, z jej wynikiem.",
    ),
    "handoff_variable_help": Text("Flow or water level", "Przepływ albo stan wody"),
    "handoff_resolution_help": Text(
        "Daily values or annual maxima", "Wartości dobowe albo maksima roczne"
    ),
    "handoff_years_help": Text(
        "Hydrological years, 1991-2020, 1991- or 2024 (daily; default: all with a "
        "value)",
        "Lata hydrologiczne, 1991-2020, 1991- albo 2024 (daily; domyślnie wszystkie z "
        "wartością)",
    ),
    "handoff_analysis_help": Text(
        "Analysis whose annual maxima are handed over (annual; default: "
        "flood_frequency.Q for the flow, none for the level)",
        "Analiza, której maksima roczne są przekazywane (annual; domyślnie "
        "flood_frequency.Q dla przepływu, dla stanu żadna)",
    ),
    "handoff_rule_resolution": Text(
        "years with resolution daily only; analysis and options "
        "with annual only, the stored result serves without options",
        "years tylko z resolution daily; analysis i options tylko z "
        "annual, bez options służy wynik zapisany",
    ),
    "handoff_option_resolution": Text(
        "The option {option} needs resolution {resolution}",
        "Opcja {option} wymaga resolution {resolution}",
    ),
    "handoff_years": Text(
        "The first year {first} is later than the last {last}",
        "Pierwszy rok {first} jest późniejszy niż ostatni {last}",
    ),
    "series_hec_description": Text(
        "Give one station's water level and flow for HEC-RAS or HEC-HMS. "
        "A tab-separated table to paste, with its start, interval and units, or a "
        "HEC-DSS file in a ZIP. A daily value is stamped at the end of its day, an "
        "hourly one at its hour; the stage is an elevation where the station catalog "
        "has a gauge zero.",
        "Podaj stan wody i przepływ stacji dla HEC-RAS albo HEC-HMS. "
        "Tabela rozdzielona tabulatorami do wklejenia, z początkiem, krokiem "
        "i jednostkami, albo plik HEC-DSS w archiwum ZIP. Wartość dobowa ma czas końca "
        "swojej doby, godzinowa swojej godziny; stan wody jest rzędną, gdy katalog "
        "stacji ma zero wodowskazu.",
    ),
    "series_hec_rule_ras": Text(
        "program=ras refuses a gap inside a column, naming its first missing time; "
        "only the stage of H,Q may end before the flow",
        "program=ras odrzuca lukę w kolumnie, podając jej pierwszy brakujący czas; "
        "tylko stan wody przy H,Q może skończyć się przed przepływem",
    ),
    "series_hec_rule_hms": Text(
        "program=hms with form=table takes one variable, a missing value an empty line",
        "program=hms z form=table przyjmuje jedną zmienną, brakującą wartość jako "
        "pusty wiersz",
    ),
    "series_hec_rule_tz": Text(
        "tz=UTC+01:00 only for an hourly series: a daily one keeps its source's day",
        "tz=UTC+01:00 tylko dla szeregu godzinowego: dobowy zachowuje dobę źródła",
    ),
    "series_hec_rule_dss": Text(
        "form=dss needs output and the extra hec (x86-64 Linux and Windows); REST "
        "answers it as an attachment",
        "form=dss wymaga output i dodatku hec (x86-64 Linux i Windows); REST zwraca "
        "go jako załącznik",
    ),
    "series_columns_description": Text(
        "Say what each column of a file of a series holds. Give the options "
        "of series export, or of series hec with program: the answer lists that file's "
        "columns in its order, each with its meaning in whole sentences, its unit and "
        "the meaning of its codes. No store is read.",
        "Opisz, co zawiera każda kolumna pliku szeregu. Podaj opcje series export "
        "albo, z program, series hec: odpowiedź wymienia kolumny tego pliku w ich "
        "kolejności, każdą ze znaczeniem w całych zdaniach, jednostką i znaczeniem jej "
        "kodów. Żaden magazyn nie jest czytany.",
    ),
    "columns_rule_program": Text(
        "program only with a daily or hourly series that has a HEC type (hec_type of "
        "datasets list)",
        "program wyłącznie z szeregiem dobowym albo godzinowym, który ma typ HEC "
        "(hec_type w datasets list)",
    ),
    "columns_rule_hms": Text(
        "program=hms with form=table takes one variable: give variables",
        "program=hms z form=table przyjmuje jedną zmienną: podaj variables",
    ),
    "columns_offline": Text(
        "The columns of a file of {dataset} (offline, from the registries)",
        "Kolumny pliku {dataset} (offline, z rejestrów)",
    ),
    "columns_station_help": Text(
        "Station of the file; the columns are the same for every station",
        "Stacja pliku; kolumny są takie same dla każdej stacji",
    ),
    "columns_variables_help": Text(
        "Comma-separated variables of the file; default: every one of the dataset (with "
        "program: H,Q)",
        "Zmienne pliku rozdzielone przecinkami; domyślnie wszystkie zbioru (z program: "
        "H,Q)",
    ),
    "columns_start_help": Text(
        "First day of the file (ISO YYYY-MM-DD); changes no column",
        "Pierwszy dzień pliku (ISO RRRR-MM-DD); nie zmienia kolumn",
    ),
    "columns_end_help": Text(
        "Last day of the file (ISO YYYY-MM-DD); changes no column",
        "Ostatni dzień pliku (ISO RRRR-MM-DD); nie zmienia kolumn",
    ),
    "columns_format_help": Text(
        "Format of series export: csv (default), json or parquet",
        "Format series export: csv (domyślnie), json albo parquet",
    ),
    "columns_program_help": Text(
        "Describe a file of series hec for ras (HEC-RAS) or hms (HEC-HMS), not of "
        "series export",
        "Opisz plik series hec dla ras (HEC-RAS) albo hms (HEC-HMS), a nie series export",
    ),
    "columns_form_help": Text(
        "Form of series hec: table (default) or dss, which also gives the parts of the "
        "pathname",
        "Postać series hec: table (domyślnie) albo dss, która podaje też części ścieżki "
        "rekordu",
    ),
    "analyses_build_description": Text(
        "Compute and store the analyses of every station. Hydrolog, Statystyk, "
        "Meteorolog and Oceanolog compute them. An analysis whose series, thresholds, "
        "definition, computation version of its command and the results it reads are unchanged is carried "
        "forward without a call, and a build resumes an interrupted one from the "
        "analyses it computed.",
        "Oblicz i zapisz analizy każdej stacji. Liczą je Hydrolog, Statystyk, "
        "Meteorolog i Oceanolog. Analiza o niezmienionych szeregach, progach, definicji, wersji "
        "obliczeń swojego polecenia i wynikach, z których korzysta, przechodzi do nowej "
        "wersji bez obliczeń, a budowa wznawia przerwaną od analiz, które ta obliczyła.",
    ),
    "analyses_list_description": Text(
        "List the stored analyses of a station. Each names its command, options, "
        "status and versions.",
        "Wypisz zapisane analizy stacji. Każda podaje polecenie, opcje, stan i wersje.",
    ),
    "analyses_read_description": Text(
        "Read one stored analysis of a station. The result comes with its provenance: "
        "the program that computed it, its versions and the series it read.",
        "Odczytaj jedną zapisaną analizę stacji. Wynik ma swoje pochodzenie: program, "
        "który go policzył, jego wersje i przeczytane szeregi.",
    ),
    "analyses_compute_description": Text(
        "Compute one analysis of a station with changed options. The program of its "
        "definition computes it now from the current series, within 30 s; nothing is "
        "stored.",
        "Policz jedną analizę stacji ze zmienionymi opcjami. Liczy ją teraz program z "
        "jej definicji, z bieżących szeregów, do 30 s; nic nie jest zapisywane.",
    ),
    "changed_options_help": Text(
        "Changed options of the analysis: name=value, pairs separated by semicolons, "
        "the numbers of a list by commas, e.g. first_year=1991;return_periods=10,100",
        "Zmienione opcje analizy: nazwa=wartość, pary oddziela średnik, liczby listy "
        "przecinek, np. first_year=1991;return_periods=10,100",
    ),
    "compute_rule_options": Text(
        "options takes the names, types and bounds that overridable of analyses list "
        "gives for the analysis; any other name or value is refused",
        "options przyjmuje nazwy, typy i granice, które dla analizy podaje overridable "
        "w analyses list; inna nazwa albo wartość jest odrzucana",
    ),
    "compute_rule_program": Text(
        "the program is that of analyses build (hydrolog, statystyk or meteorolog); no "
        "option chooses it; an analysis of an hourly series or of a platform's profiles "
        "is stored only",
        "program jest ten co w analyses build (hydrolog, statystyk albo meteorolog); "
        "żadna opcja go nie wybiera; analizy szeregu godzinowego albo profili platformy "
        "są tylko zapisane",
    ),
    "read_station": Text(
        "Reads the current versions of the station {station}; nothing is written",
        "Odczyt bieżących wersji stacji {station}; nic nie jest zapisywane",
    ),
    "analyses_export_description": Text(
        "Export the stored analyses of a station as JSON or CSV. The file carries "
        "the attribution.",
        "Wyeksportuj zapisane analizy stacji jako JSON albo CSV. Plik niesie atrybucję.",
    ),
    "analyses_rule_program": Text(
        "the programs: hydrolog, statystyk, meteorolog and oceanolog (for the sea) on "
        "PATH, else those the settings OBSERWATOR_HYDROLOG_COMMAND, "
        "OBSERWATOR_STATYSTYK_COMMAND, OBSERWATOR_METEOROLOG_COMMAND and "
        "OBSERWATOR_OCEANOLOG_COMMAND name; no option chooses them; without one the "
        "analyses it computes stay as they are and the status is partial",
        "programy: hydrolog, statystyk, meteorolog i oceanolog (dla morza) ze ścieżki "
        "PATH albo podane w ustawieniach OBSERWATOR_HYDROLOG_COMMAND, "
        "OBSERWATOR_STATYSTYK_COMMAND, OBSERWATOR_METEOROLOG_COMMAND i "
        "OBSERWATOR_OCEANOLOG_COMMAND; żadna opcja ich nie wybiera; bez jednego z nich "
        "analizy, które liczy, zostają bez zmian, a status to partial",
    ),
    "analyses_rule_station": Text(
        "the station code names the provider: 9 digits IMGW-PIB, a WIGOS "
        "identifier ČHMÚ, SMHI-…, SYKE-… and FMI-… the national services of Sweden "
        "and Finland",
        "kod stacji wskazuje dostawcę: 9 cyfr IMGW-PIB, identyfikator WIGOS ČHMÚ, "
        "SMHI-…, SYKE-… i FMI-… służby krajowe Szwecji i Finlandii",
    ),
    "catchments_build_description": Text(
        "Build the catchments of a provider's gauges. They are read from Kartograf's "
        "store, CAMELS-PL's for IMGW-PIB or CAMELS-CZ's for ČHMÚ: each gauge gets its "
        "catchment at full resolution and simplified for the map, its area and the "
        "gauges upstream; unchanged Kartograf files keep the current version.",
        "Zbuduj zlewnie wodowskazów dostawcy. Są czytane z magazynu Kartografa, z "
        "CAMELS-PL dla IMGW-PIB albo z CAMELS-CZ dla ČHMÚ: każdy wodowskaz dostaje "
        "zlewnię w pełnej rozdzielczości i uproszczoną do mapy, jej powierzchnię i "
        "wodowskazy powyżej; niezmienione pliki Kartografa zostawiają bieżącą wersję.",
    ),
    "catchments_read_description": Text(
        "Read a gauge's catchment. Its area, the gauges upstream and the outlines of all "
        "of them simplified for a map; catchments export gives the full ones.",
        "Odczytaj zlewnię wodowskazu. Jej powierzchnia, wodowskazy powyżej i granice ich "
        "zlewni uproszczone dla mapy; pełne daje catchments export.",
    ),
    "catchments_list_description": Text(
        "List the catchments. Each gives the gauge's area, the gauges upstream and the "
        "release of CAMELS-PL or CAMELS-CZ.",
        "Wypisz zlewnie. Każda podaje powierzchnię, wodowskazy powyżej i wydanie "
        "CAMELS-PL albo CAMELS-CZ.",
    ),
    "catchments_export_description": Text(
        "Export catchments as GeoJSON or GeoPackage. One gauge's or every one of a "
        "provider; the file carries the attribution: the citation of CAMELS-PL or "
        "CAMELS-CZ with the provider's lines.",
        "Wyeksportuj zlewnie do GeoJSON albo GeoPackage. Jednego wodowskazu albo "
        "wszystkie jednego dostawcy; plik niesie atrybucję: cytowanie CAMELS-PL albo "
        "CAMELS-CZ z liniami dostawcy.",
    ),
    "catchments_rule_kartograf": Text(
        "Kartograf's store: kartograf_root, else Kartograf's default store "
        "(KARTOGRAF_ROOT, then root in nogat.toml section kartograf, else "
        "<data_dir>/kartograf); it needs CAMELS-PL or CAMELS-CZ (kartograf hydro "
        "download --product camels --country pl|cz --whole-country) and the extra "
        "catchments",
        "magazyn Kartografa: kartograf_root, inaczej domyślny magazyn Kartografa "
        "(KARTOGRAF_ROOT, potem root w nogat.toml w sekcji kartograf, inaczej "
        "<data_dir>/kartograf); potrzebuje CAMELS-PL albo CAMELS-CZ (kartograf hydro "
        "download --product camels --country pl|cz --whole-country) i dodatku "
        "catchments",
    ),
    "catchments_export_rule_gpkg": Text(
        "format=gpkg needs output; REST answers every format as an attachment",
        "format=gpkg wymaga output; REST zwraca każdy format jako załącznik",
    ),
    "commands_list_description": Text(
        "List the catalog commands. Each gives its tool name, effects and routes; start "
        "here, then get the options of one command with commands schema.",
        "Wypisz komendy katalogu. Każda podaje nazwę narzędzia, skutki i trasy; zacznij "
        "tutaj, a opcje jednej komendy pobierz przez commands schema.",
    ),
    "commands_schema_description": Text(
        "Describe a command or the whole catalog. In the document obserwator-commands/1 "
        "each command has its options, effects, rules, examples and errors.",
        "Opisz komendę albo cały katalog. W dokumencie obserwator-commands/1 każda "
        "komenda ma opcje, skutki, reguły, przykłady i błędy.",
    ),
    "commands_guide_format_help": Text("Kind of guide", "Rodzaj przewodnika"),
    "commands_guide_inject_help": Text(
        "AGENTS.md of another repository: Obserwator's block in it is replaced, or added "
        "when missing (with format agents-md-block)",
        "AGENTS.md innego repozytorium: blok Obserwatora jest w nim zastępowany albo "
        "dopisywany (z formatem agents-md-block)",
    ),
    "inject_needs_block": Text(
        "The option inject needs format agents-md-block",
        "Opcja inject wymaga formatu agents-md-block",
    ),
    "path_missing": Text(
        "The option {name} names a path that does not exist: {path}",
        "Opcja {name} wskazuje ścieżkę, która nie istnieje: {path}",
    ),
    "meaning_format_block": Text(
        "the block for the AGENTS.md of a repository that uses Obserwator",
        "blok do AGENTS.md repozytorium, które używa Obserwatora",
    ),
    "datasets_list_family_help": Text(
        "Dataset family: hydro, meteo or groundwater; none = all",
        "Rodzina zbiorów: hydro, meteo albo groundwater; brak = wszystkie",
    ),
    "datasets_list_provider_help": Text(
        "Dataset provider: IMGW (IMGW-PIB), CHMU (ČHMÚ) or the ID of a provider file; "
        "none = all providers",
        "Dostawca zbiorów: IMGW (IMGW-PIB), CHMU (ČHMÚ) albo identyfikator z pliku "
        "dostawcy; brak = wszyscy dostawcy",
    ),
    "stations_find_family_help": Text(
        "Station kind; none = every kind",
        "Rodzaj stacji; brak = każdy rodzaj",
    ),
    "stations_find_query_help": Text(
        "Fragment of the name or river, or a code prefix",
        "Fragment nazwy lub rzeki albo prefiks kodu",
    ),
    "stations_find_source_help": Text(
        "live: the providers' station lists, live (IMGW-PIB coordinates from its "
        "current-data API); store: the current station catalogs of the data root",
        "live: listy stacji dostawców na żywo (współrzędne IMGW-PIB z jego API "
        "danych bieżących); store: bieżące katalogi stacji katalogu danych",
    ),
    "stations_find_root_help": Text(
        "Data root whose current catalogs are read (with source=store)",
        "Katalog danych, którego bieżące katalogi stacji są czytane (przy "
        "source=store)",
    ),
    "stations_find_provider_help": Text(
        "Station provider, an id of datasets providers (e.g. IMGW, CHMU, PIG); "
        "none = all providers",
        "Dostawca stacji, identyfikator z datasets providers (np. IMGW, CHMU, PIG); "
        "brak = wszyscy dostawcy",
    ),
    "stations_find_bbox_help": Text(
        "Area: west,south,east,north in WGS84 degrees (e.g. 16.5,51.3,17.9,51.7); "
        "stations without coordinates are left out",
        "Obszar: zachód,południe,wschód,północ w stopniach WGS84 (np. "
        "16.5,51.3,17.9,51.7); stacje bez współrzędnych są pomijane",
    ),
    "current_hydro_station_option_help": Text(
        "Station code (9 digits); none = all stations",
        "Kod stacji (9 cyfr); brak = wszystkie stacje",
    ),
    "current_synop_station_option_help": Text(
        "Synoptic station code (5 digits); none = all stations",
        "Kod stacji synoptycznej (5 cyfr); brak = wszystkie stacje",
    ),
    "current_synop_station_name_help": Text(
        "Fragment of the synoptic station name (case-insensitive)",
        "Fragment nazwy stacji synoptycznej (bez wielkości liter)",
    ),
    "current_warnings_family_help": Text(
        "Warning kind: hydro or meteo; none = both",
        "Rodzaj ostrzeżeń: hydro albo meteo; brak = oba",
    ),
    "current_hydro_states_main_only_help": Text(
        "Main stations only",
        "Tylko stacje główne",
    ),
    "pmaxtp_read_ind_x_help": Text(
        "X index of the PMAXTP grid cell",
        "Indeks X komórki siatki PMAXTP",
    ),
    "pmaxtp_read_ind_y_help": Text(
        "Y index of the PMAXTP grid cell",
        "Indeks Y komórki siatki PMAXTP",
    ),
    "pmaxtp_read_version_help": Text(
        "Cell version: version directory or cell.json; absolute or relative to root "
        "(default: the current one)",
        "Wersja komórki: katalog wersji albo cell.json; bezwzględna albo względna do "
        "root (domyślnie bieżąca)",
    ),
    "store_versions_kind_help": Text(
        "Kind of version: archive, pmaxtp (raw root), series, catalog, analyses, "
        "catchments or profiles (data root); none = all",
        "Rodzaj wersji: archive, pmaxtp (katalog surowy), series, catalog, analyses, "
        "catchments albo profiles (katalog danych); brak = wszystkie",
    ),
    "store_versions_provider_help": Text(
        "Provider: IMGW (IMGW-PIB), CHMU (ČHMÚ) or the ID of a provider file; none = "
        "all providers",
        "Dostawca: IMGW (IMGW-PIB), CHMU (ČHMÚ) albo identyfikator z pliku dostawcy; "
        "brak = wszyscy dostawcy",
    ),
    "store_scan_kind_help": Text(
        "Entry kind: archive, series, catalog, pmaxtp, analyses, catchments, "
        "observation or problem; none = all",
        "Rodzaj wpisów: archive, series, catalog, pmaxtp, analyses, catchments, "
        "observation albo problem; brak = wszystkie",
    ),
    "store_scan_provider_help": Text(
        "Entry provider: IMGW (IMGW-PIB), CHMU (ČHMÚ) or the ID of a provider file; "
        "none = all providers (problems without a slot always)",
        "Dostawca wpisów: IMGW (IMGW-PIB), CHMU (ČHMÚ) albo identyfikator z pliku "
        "dostawcy; brak = wszyscy dostawcy (problemy bez slotu zawsze)",
    ),
    "store_sync_plan_help": Text(
        "obserwator-plan/1 plan file, the output of --check --json (instead of datasets, "
        "years, months and stations)",
        "Plik planu obserwator-plan/1, wynik --check --json (zamiast datasets, years, "
        "months i stations)",
    ),
    "store_catalog_provider_help": Text(
        "Catalog provider, an id of datasets providers (e.g. IMGW for IMGW-PIB, CHMU "
        "for ČHMÚ, PIG for PIG-PIB); one catalog version of one provider per call",
        "Dostawca katalogu, identyfikator z datasets providers (np. IMGW dla IMGW-PIB, "
        "CHMU dla ČHMÚ, PIG dla PIG-PIB); jedna wersja katalogu jednego dostawcy na "
        "wywołanie",
    ),
    "store_import_provider_file_help": Text(
        "Provider file of a provider fed by files: one of the files [obserwator] "
        "provider_files of nogat.toml lists; a relative path lies in the directory of "
        "nogat.toml",
        "Plik dostawcy zasilanego plikami: jeden z plików, które wymienia [obserwator] "
        "provider_files w nogat.toml; ścieżka względna leży w katalogu nogat.toml",
    ),
    "store_import_staging_help": Text(
        "Instead of provider_file: the directory of a provider's interim capture "
        "(PIG-PIB), runs <YYYY-MM-DDTHHMMSSZ>/ with manifest.jsonl; only the raw "
        "root is written",
        "Zamiast provider_file: katalog przechwytywania tymczasowego dostawcy "
        "(PIG-PIB), przebiegi <YYYY-MM-DDTHHMMSSZ>/ z manifest.jsonl; zapisywany jest "
        "tylko katalog surowy",
    ),
    "store_import_rule": Text(
        "every file is read and checked before anything is written; a provider file "
        "that nogat.toml does not list or that has a problem, a missing file or a file "
        "not of the documented form is refused (validation_error)",
        "każdy plik jest czytany i sprawdzany, zanim cokolwiek zostanie zapisane; plik "
        "dostawcy, którego nogat.toml nie wymienia albo który ma problem, brakujący plik "
        "albo plik w nieopisanej postaci są odrzucane (validation_error)",
    ),
    "store_import_staging_rule": Text(
        "with staging, a file that does not match its manifest's size and SHA-256 is "
        "refused before anything is written; a table's run is kept only when complete, "
        "an answer that is not 200 is left out, and a second import of the same runs "
        "is unchanged",
        "z opcją staging plik niezgodny z rozmiarem i SHA-256 w manifeście jest "
        "odrzucany, zanim cokolwiek zostanie zapisane; przebieg tabeli jest zachowywany "
        "tylko pełny, odpowiedź inna niż 200 jest pomijana, a drugi import tych samych "
        "przebiegów daje unchanged",
    ),
    "store_catalog_user_locations_help": Text(
        "User's UTF-8 CSV file with the columns "
        "station_code,latitude,longitude[,source]",
        "Plik CSV UTF-8 użytkownika z kolumnami "
        "station_code,latitude,longitude[,source]",
    ),
    "store_export_version_help": Text(
        "Archive version: version directory, archive file or sidecar; absolute or "
        "relative to root",
        "Wersja archiwum: katalog wersji, plik archiwum albo sidecar; bezwzględna "
        "albo względna do root",
    ),
    "store_export_root_help": Text(
        "Raw root: base of the version",
        "Katalog surowy: podstawa wersji",
    ),
    "store_export_format_help": Text(
        "Result format: csv or jsonl",
        "Format wyniku: csv albo jsonl",
    ),
    "series_select_years_help": Text(
        "Years: numbers or ranges (default: all years of the series)",
        "Roczniki: liczby lub zakresy (domyślnie wszystkie lata szeregu)",
    ),
    "series_summary_stations_help": Text(
        "Comma-separated station codes (9 digits of IMGW-PIB or WIGOS identifiers; "
        "default: all)",
        "Kody stacji (9 cyfr IMGW-PIB albo identyfikatory WIGOS) rozdzielone "
        "przecinkami (domyślnie wszystkie)",
    ),
    "series_export_format_help": Text(
        "Export format: csv, json or parquet (parquet needs output)",
        "Format eksportu: csv, json albo parquet (parquet wymaga output)",
    ),
    "series_hec_dataset_help": Text(
        "Daily or hourly series with a HEC type: pl.imgw.hydro_daily, "
        "cz.chmu.hydro_daily, pl.imgw.hydro_subdaily or cz.chmu.hydro_subdaily (key, "
        "slug or legacy alias)",
        "Szereg dobowy albo godzinowy z typem HEC: pl.imgw.hydro_daily, "
        "cz.chmu.hydro_daily, pl.imgw.hydro_subdaily albo cz.chmu.hydro_subdaily "
        "(klucz, slug albo alias legacy)",
    ),
    "series_hec_variables_help": Text(
        "Q (flow), H (stage) or H,Q (stage and flow, the stage first)",
        "Q (przepływ), H (stan wody) albo H,Q (stan i przepływ, stan pierwszy)",
    ),
    "series_hec_program_help": Text(
        "Program: ras (HEC-RAS) or hms (HEC-HMS)",
        "Program: ras (HEC-RAS) albo hms (HEC-HMS)",
    ),
    "series_hec_form_help": Text(
        "Form: table (to paste into the program's editor) or dss (a HEC-DSS file in a "
        "ZIP; needs output and the extra hec)",
        "Postać: table (do wklejenia w edytorze programu) albo dss (plik HEC-DSS w "
        "archiwum ZIP; wymaga output i dodatku hec)",
    ),
    "series_hec_stage_help": Text(
        "Stage: elevation (m in the datum of the gauge zero, H plus the zero; the "
        "default where the station catalog has a zero) or gauge (m above the zero; the "
        "default elsewhere)",
        "Stan wody: elevation (m w układzie zera wodowskazu, H plus zero; domyślnie, "
        "gdy katalog stacji ma zero) albo gauge (m nad zerem; domyślnie w pozostałych "
        "przypadkach)",
    ),
    "series_hec_tz_help": Text(
        "Zone of the stamps: UTC or UTC+01:00 (without summer time; an hourly series "
        "only)",
        "Strefa czasu: UTC albo UTC+01:00 (bez czasu letniego; tylko szereg godzinowy)",
    ),
    "series_hec_output_help": Text(
        "The ZIP of form=dss to write (its directory is created when missing)",
        "Plik ZIP formy dss do zapisania (katalog jest tworzony, gdy go brak)",
    ),
    "analyses_version_help": Text(
        "Analyses version: version directory, analyses.json or sidecar; absolute or "
        "relative to root (default: the current version of the station's provider)",
        "Wersja analiz: katalog wersji, analyses.json albo sidecar; bezwzględna albo "
        "względna do root (domyślnie bieżąca wersja dostawcy stacji)",
    ),
    "analyses_root_help": Text(
        "Data root: base of a relative version or the root whose current analyses "
        "are read",
        "Katalog danych: podstawa względnej wersji albo katalog, którego bieżące "
        "analizy są czytane",
    ),
    "analyses_stations_help": Text(
        "Compute only these stations (comma-separated codes); the others are carried "
        "forward as they are",
        "Oblicz tylko te stacje (kody rozdzielone przecinkami); pozostałe przechodzą "
        "bez zmian",
    ),
    "analyses_build_analyses_help": Text(
        "Compute only these analyses (comma-separated ids) and those they depend on, "
        "where their inputs changed; the other results are carried forward as they "
        "are, even when stale, until a build without this option",
        "Oblicz tylko te analizy (identyfikatory rozdzielone przecinkami) i te, od "
        "których zależą, gdzie zmieniły się ich dane wejściowe; pozostałe wyniki "
        "przechodzą bez zmian, nawet nieaktualne, do budowy bez tej opcji",
    ),
    "workers_help": Text(
        "Processes run at a time",
        "Liczba procesów uruchamianych naraz",
    ),
    "analysis_help": Text(
        "Id of the analysis, e.g. flood_frequency.Q",
        "Identyfikator analizy, np. flood_frequency.Q",
    ),
    "analyses_ids_help": Text(
        "Ids of the analyses to export (default: every stored one)",
        "Identyfikatory analiz do eksportu (domyślnie wszystkie zapisane)",
    ),
    "analyses_export_format_help": Text(
        "Export format: json (one document) or csv (one row per value)",
        "Format eksportu: json (jeden dokument) albo csv (wiersz na wartość)",
    ),
    "export_station_analyses": Text(
        "the analyses of the station {station} as {format}",
        "analizy stacji {station} jako {format}",
    ),
    "read_station_analyses": Text(
        "Reads the analyses of the station {station} in {path}",
        "Odczyt analiz stacji {station} w {path}",
    ),
    "catchments_version_help": Text(
        "Catchments version: version directory, catchments.json or sidecar; absolute "
        "or relative to root (default: the current version)",
        "Wersja zlewni: katalog wersji, catchments.json albo sidecar; bezwzględna albo "
        "względna do root (domyślnie bieżąca wersja)",
    ),
    "catchments_root_help": Text(
        "Data root: base of a relative version or the root whose current catchments "
        "are read",
        "Katalog danych: podstawa względnej wersji albo katalog, którego bieżące "
        "zlewnie są czytane",
    ),
    "kartograf_root_help": Text(
        "Kartograf's store to read the catchments from; default: Kartograf's default "
        "store (KARTOGRAF_ROOT)",
        "Magazyn Kartografa, z którego czytane są zlewnie; domyślnie: domyślny magazyn "
        "Kartografa (KARTOGRAF_ROOT)",
    ),
    "catchments_build_provider_help": Text(
        "Whose gauges: IMGW (IMGW-PIB, from CAMELS-PL) or CHMU (ČHMÚ, from CAMELS-CZ)",
        "Czyje wodowskazy: IMGW (IMGW-PIB, z CAMELS-PL) albo CHMU (ČHMÚ, z CAMELS-CZ)",
    ),
    "catchments_provider_help": Text(
        "Whose gauges: IMGW (IMGW-PIB) or CHMU (ČHMÚ); default: the provider of the "
        "gauges named, else IMGW",
        "Czyje wodowskazy: IMGW (IMGW-PIB) albo CHMU (ČHMÚ); domyślnie dostawca "
        "podanych wodowskazów, inaczej IMGW",
    ),
    "catchments_stations_help": Text(
        "Only these gauges (comma-separated codes of one provider), in this order "
        "(default: every gauge by code)",
        "Tylko te wodowskazy (kody jednego dostawcy rozdzielone przecinkami), w tej "
        "kolejności (domyślnie wszystkie według kodu)",
    ),
    "catchments_station_help": Text(
        "One gauge's catchment (its code; default: every catchment of the provider)",
        "Zlewnia jednego wodowskazu (jego kod; domyślnie wszystkie zlewnie dostawcy)",
    ),
    "catchments_export_format_help": Text(
        "Export format: geojson or gpkg (a GeoPackage, needs output)",
        "Format eksportu: geojson albo gpkg (GeoPackage, wymaga output)",
    ),
    "export_catchments": Text(
        "{count} catchments as {format}",
        "{count} zlewni jako {format}",
    ),
    "export_catchment": Text(
        "the catchment of the gauge {station} as {format}",
        "zlewni wodowskazu {station} jako {format}",
    ),
    "read_catchments": Text(
        "Reads {count} catchments in {path}",
        "Odczyt {count} zlewni w {path}",
    ),
    "commands_schema_command_help": Text(
        "Name of a catalog command; none = the whole obserwator-commands/1 catalog",
        "Nazwa komendy katalogu; brak = cały katalog obserwator-commands/1",
    ),
    "pattern_station": Text(
        "station code of 9 digits (IMGW-PIB), a WIGOS identifier, e.g. 0-203-1-001000, "
        "or <ID>-<code> of a provider fed by files, alone or as <provider>:<code>",
        "kod stacji z 9 cyfr (IMGW-PIB), identyfikator WIGOS, np. 0-203-1-001000, "
        "albo <ID>-<kod> dostawcy zasilanego plikami, sam albo jako <dostawca>:<kod>",
    ),
    "pattern_imgw_station": Text(
        "IMGW-PIB station code of 9 digits, alone or as IMGW:<code>",
        "kod stacji IMGW-PIB z 9 cyfr, sam albo jako IMGW:<kod>",
    ),
    "pattern_catchment_station": Text(
        "code of a gauge: 9 digits of IMGW-PIB or a WIGOS identifier of ČHMÚ, e.g. "
        "0-203-1-001000",
        "kod wodowskazu: 9 cyfr IMGW-PIB albo identyfikator WIGOS ČHMÚ, np. "
        "0-203-1-001000",
    ),
    "pattern_synop_station": Text(
        "synoptic station code of 5 digits",
        "kod stacji synoptycznej z 5 cyfr",
    ),
    "pattern_assignments": Text(
        "name=value pairs separated by semicolons, e.g. first_year=1991;alpha=0.05",
        "pary nazwa=wartość oddzielone średnikami, np. first_year=1991;alpha=0.05",
    ),
    "pattern_pace_until": Text(
        "local time HH:MM (24 h), e.g. 06:30",
        "czas lokalny GG:MM (24 h), np. 06:30",
    ),
    "group_datasets": Text(
        "Registry of providers and datasets: list, files and download",
        "Rejestr dostawców i zbiorów: lista, pliki i pobieranie",
    ),
    "group_variables": Text(
        "Registry of variables: units, definitions and the providers' codes",
        "Rejestr zmiennych: jednostki, definicje i kody dostawców",
    ),
    "group_stations": Text(
        "Stations: search, card and export",
        "Stacje: wyszukiwanie, karta i eksport",
    ),
    "group_current": Text(
        "Current data: the current values of every provider and IMGW-PIB's own views",
        "Dane bieżące: bieżące wartości każdego dostawcy i widoki IMGW-PIB",
    ),
    "group_pmaxtp": Text(
        "PMAXTP maximum precipitation",
        "Opady maksymalne PMAXTP",
    ),
    "group_store": Text(
        "Versioned store",
        "Wersjonowany magazyn",
    ),
    "group_series": Text(
        "Station series",
        "Szeregi stacji",
    ),
    "group_analyses": Text(
        "Analyses of the stations computed by Hydrolog, Statystyk, Meteorolog and "
        "Oceanolog",
        "Analizy stacji obliczone programami Hydrolog, Statystyk, Meteorolog i Oceanolog",
    ),
    "group_catchments": Text(
        "Catchments of IMGW-PIB's (CAMELS-PL) and ČHMÚ's (CAMELS-CZ) gauges, read from "
        "Kartograf's store",
        "Zlewnie wodowskazów IMGW-PIB (CAMELS-PL) i ČHMÚ (CAMELS-CZ), czytane z "
        "magazynu Kartografa",
    ),
    "group_commands": Text(
        "Description of the command catalog",
        "Opis katalogu komend",
    ),
    "stations_rule": Text(
        "stations required for cz.chmu.* datasets; for the per-station synop archives "
        "of IMGW-PIB 9-digit codes, optional in store sync (none = "
        "every station of the folder index), datasets files and datasets download "
        "need them or months; not allowed for the other pl.imgw.* datasets; codes in "
        "the grammar of the dataset's provider",
        "stations wymagane dla zbiorów cz.chmu.*; dla archiwów synop IMGW-PIB "
        "publikowanych osobno dla każdej stacji 9-cyfrowe kody, opcjonalne w store "
        "sync (brak = każda stacja z indeksu folderu), datasets files i "
        "datasets download wymagają ich albo months; niedozwolone dla innych zbiorów "
        "pl.imgw.*; kody według gramatyki dostawcy zbioru",
    ),
    "months_rule": Text(
        "months only for pl.imgw.* datasets",
        "months wyłącznie dla zbiorów pl.imgw.*",
    ),
    "variables_rule": Text(
        "variables only from the variables of the dataset",
        "variables wyłącznie ze zmiennych zbioru",
    ),
    "start_rule": Text(
        "start not later than end",
        "start nie później niż end",
    ),
    "half_year_rule": Text(
        "a semi-annual series only with year_type=hydrological",
        "szereg półroczny wyłącznie z year_type=hydrological",
    ),
    "output_rule": Text(
        "output is one file: an existing file needs force and a file in a store is a "
        "conflict",
        "output to jeden plik: istniejący plik wymaga force, a plik w magazynie to "
        "konflikt",
    ),
    "archive_rule_1": Text(
        "years not earlier than the first year of the dataset (first_year)",
        "roczniki nie wcześniejsze niż pierwszy rocznik zbioru (first_year)",
    ),
    "archive_rule_2": Text(
        "years required except for cz.chmu.meteo_daily and "
        "cz.chmu.groundwater_characteristic, whose files cover the whole history of "
        "a station (years not allowed there)",
        "years wymagane poza cz.chmu.meteo_daily i cz.chmu.groundwater_characteristic, "
        "których pliki obejmują całą historię stacji (tam years niedozwolone)",
    ),
    "archive_rule_3": Text(
        "params only for pl.imgw.hydro_semiannual",
        "params wyłącznie dla pl.imgw.hydro_semiannual",
    ),
    "release_rule": Text(
        "release only for a dataset published in releases (pl.camels.release, "
        "cz.camelschmu.release: one ZIP of every gauge, so no years, months, params or "
        "stations); CAMELS-PL 1.0.0 is refused",
        "release wyłącznie dla zbioru publikowanego wydaniami (pl.camels.release, "
        "cz.camelschmu.release: jeden ZIP wszystkich wodowskazów, więc bez years, "
        "months, params i stations); CAMELS-PL 1.0.0 jest odrzucane",
    ),
    "store_rule_1": Text(
        "datasets of one kind: country archives pl.imgw.*, the telemetry "
        "pl.imgw.hydro_telemetry, the synop station archives "
        "pl.imgw.meteo_synop_daily or station files cz.chmu.*",
        "zbiory jednego rodzaju: archiwa krajowe pl.imgw.*, telemetria "
        "pl.imgw.hydro_telemetry, archiwa stacji synoptycznych "
        "pl.imgw.meteo_synop_daily albo pliki stacji cz.chmu.*",
    ),
    "store_rule_2": Text(
        "years not earlier than the first year of each dataset",
        "roczniki nie wcześniejsze niż pierwszy rocznik każdego zbioru",
    ),
    "store_rule_3": Text(
        "years required for pl.imgw.* datasets, optional for the ČHMÚ files of a year "
        "or month: cz.chmu.hydro_daily, _hourly, cz.chmu.groundwater_daily, _weekly "
        "and _recent (none = the years published in the station listing), and not "
        "allowed for cz.chmu.meteo_daily and cz.chmu.groundwater_characteristic",
        "years wymagane dla zbiorów pl.imgw.*, opcjonalne dla plików ČHMÚ roku albo "
        "miesiąca: cz.chmu.hydro_daily, _hourly, cz.chmu.groundwater_daily, _weekly "
        "i _recent (brak = lata opublikowane w listingu stacji) i niedozwolone dla "
        "cz.chmu.meteo_daily i cz.chmu.groundwater_characteristic",
    ),
    "series_rule_1": Text(
        "exactly one of: version or root+dataset (the current series version of the "
        "dataset)",
        "dokładnie jedno z: version albo root+dataset (bieżąca wersja szeregu zbioru)",
    ),
    "pattern_default": Text("pattern {pattern}", "wzorzec {pattern}"),
    "line_unreadable": Text(
        "The command line cannot be read: {error}",
        "Nie można odczytać wiersza polecenia: {error}",
    ),
    "line_needs_command": Text(
        "Give a command: obserwator <group> <command> --option value; the groups: {groups}",
        "Podaj komendę: obserwator <grupa> <komenda> --opcja wartość; grupy: {groups}",
    ),
    "line_unknown_group": Text(
        "Unknown command group {group!r}; the groups of the catalog: {groups}",
        "Nieznana grupa komend {group!r}; grupy katalogu: {groups}",
    ),
    "line_needs_group_command": Text(
        "Give a command of the group {group}: {commands}",
        "Podaj komendę grupy {group}: {commands}",
    ),
    "line_describes": Text(
        "{flag} prints a description and is no part of a call; the options of a "
        'command: obserwator commands schema --command "<group> <command>"',
        "{flag} wypisuje opis i nie jest częścią wywołania; opcje komendy: "
        'obserwator commands schema --command "<grupa> <komenda>"',
    ),
    "line_extra_word": Text(
        "Unexpected word {word!r} in obserwator {command}: the command takes only options, "
        "--name value",
        "Nieoczekiwane słowo {word!r} w obserwator {command}: komenda przyjmuje wyłącznie "
        "opcje --nazwa wartość",
    ),
    "line_unknown_option": Text(
        "Unknown option {flag} of the command obserwator {command}",
        "Nieznana opcja {flag} komendy obserwator {command}",
    ),
    "line_switch_value": Text(
        "The switch {flag} of the command obserwator {command} takes no value",
        "Przełącznik {flag} komendy obserwator {command} nie przyjmuje wartości",
    ),
    "line_needs_value": Text(
        "The option {flag} of the command obserwator {command} needs a value",
        "Opcja {flag} komendy obserwator {command} wymaga wartości",
    ),
    "not_a_run_flag": Text(
        "{name!r} is no flag of a run of the command {command}: options go into "
        "options, and the flags of a run are {flags}",
        "{name!r} nie jest flagą uruchomienia komendy {command}: opcje podaje się w "
        "options, a flagi uruchomienia to {flags}",
    ),
    "command_has_no_check": Text(
        "The command {command} has no --check: it is a check itself or only reads",
        "Komenda {command} nie ma --check: sama jest sprawdzeniem albo tylko odczytuje",
    ),
    # command_for_version
    "version_outside_root": Text(
        "The version {version} lies outside the root {root}: give its path relative "
        "to the root",
        "Wersja {version} leży poza katalogiem {root}: podaj jej ścieżkę względem "
        "niego",
    ),
    "version_in_no_root": Text(
        "The version {version} lies in no raw or data root: give its root (root)",
        "Wersja {version} nie leży w żadnym katalogu surowym ani danych: podaj jej "
        "katalog (root)",
    ),
    "not_a_version": Text(
        "{version} is no version of a root: give the version directory, its main "
        "file or its sidecar, relative to the root, as iter_store names them",
        "{version} nie jest wersją katalogu: podaj katalog wersji, jej plik główny "
        "albo sidecar względem korzenia, tak jak nazywa je iter_store",
    ),
    "version_not_found": Text(
        "The root {root} has no version {version}",
        "Katalog {root} nie ma wersji {version}",
    ),
    "version_meta_mismatch": Text(
        "The sidecar of {version} does not describe it: {field} is {value!r}, the "
        "store layout gives {expected!r}",
        "Sidecar wersji {version} jej nie opisuje: {field} ma wartość {value!r}, a "
        "układ magazynu daje {expected!r}",
    ),
    "version_request_invalid": Text(
        "The sidecar of {version} has an invalid {field}: {value!r}",
        "Sidecar wersji {version} ma niepoprawne pole {field}: {value!r}",
    ),
    "version_command_missing_field": Text(
        "The command of {version} cannot be rebuilt: its sidecar has no {field}. Pin "
        "it as local data, or give its command yourself",
        "Nie można odtworzyć komendy wersji {version}: jej sidecar nie ma pola "
        "{field}. Przypnij ją jako dane lokalne albo podaj komendę samodzielnie",
    ),
    "version_command_user_locations": Text(
        "The command of the catalog version {version} cannot be rebuilt: it was built "
        "with the coordinates file {name!r}, whose path the sidecar does not record. "
        "Pin it as local data, or run obserwator stations build --provider {provider} "
        "--user-locations-file <file> with that file",
        "Nie można odtworzyć komendy wersji katalogu {version}: zbudowano ją z pliku "
        "współrzędnych {name!r}, którego ścieżki sidecar nie zapisuje. Przypnij ją "
        "jako dane lokalne albo uruchom obserwator stations build --provider {provider} "
        "--user-locations-file <plik> z tym plikiem",
    ),
    "version_command_unselected": Text(
        "The command of {version} cannot be rebuilt: obserwator store sync --datasets "
        "{dataset} selects no file {server_path} (a file name this release does not "
        "download). Pin it as local data",
        "Nie można odtworzyć komendy wersji {version}: obserwator store sync --datasets "
        "{dataset} nie wybiera pliku {server_path} (nazwy, której to wydanie nie "
        "pobiera). Przypnij ją jako dane lokalne",
    ),
    "version_command_capture": Text(
        "The command of {version} cannot be rebuilt: it is a capture of {dataset}, the "
        "answers its source gave on one UTC day, which no request gives again. Pin it "
        "as local data",
        "Nie można odtworzyć komendy wersji {version}: to zapis odpowiedzi zbioru "
        "{dataset}, czyli tego, co źródło podało w ciągu jednej doby UTC, a żadne "
        "zapytanie nie poda tego ponownie. Przypnij ją jako dane lokalne",
    ),
    "version_command_other_edition": Text(
        "The command of {version} cannot be rebuilt: it is of the PMAXTP atlas "
        "{stored}, and IMGW-PIB is asked for the atlas {edition}. Pin it as local data",
        "Nie można odtworzyć komendy wersji {version}: to komórka atlasu PMAXTP "
        "{stored}, a IMGW-PIB podaje teraz atlas {edition}. Przypnij ją jako dane "
        "lokalne",
    ),
    "version_command_fed_by_files": Text(
        "The command of {version} cannot be rebuilt: it is a file of {provider}, a "
        "provider fed by files, which its operator delivers. Pin it as local data; "
        "obserwator store import --provider-file with the provider file of {provider} "
        "keeps the files it names now",
        "Nie można odtworzyć komendy wersji {version}: to plik dostawcy {provider} "
        "zasilanego plikami, który dostarcza jego operator. Przypnij ją jako dane "
        "lokalne; obserwator store import --provider-file z plikiem dostawcy {provider} "
        "zachowuje pliki, które ten plik wskazuje teraz",
    ),
    # Meanings of the enumeration values of the catalog (``enum`` of an option).
    "meaning_kind_hydro": Text(
        "Hydrological data: water levels, flows, water temperatures",
        "Dane hydrologiczne: stany, przepływy, temperatury wody",
    ),
    "meaning_kind_meteo": Text(
        "Meteorological data: climate, precipitation, synoptic",
        "Dane meteorologiczne: klimatyczne, opadowe, synoptyczne",
    ),
    "meaning_kind_groundwater": Text(
        "Hydrogeological data: groundwater levels of boreholes, yields of springs, "
        "water temperatures",
        "Dane hydrogeologiczne: zwierciadło wody w otworach, wydajności źródeł, "
        "temperatury wody",
    ),
    "meaning_kind_sea": Text(
        "Oceanographic data: tide gauges, moorings, buoys and ADCPs of the Baltic "
        "(Copernicus Marine): sea level, temperature, salinity, currents, waves",
        "Dane oceanograficzne: mareografy, stacje kotwiczone, boje i profilomierze "
        "ADCP Bałtyku (Copernicus Marine): poziom morza, temperatura, zasolenie, "
        "prądy, falowanie",
    ),
    # The profiles of a platform (ADR-047).
    "group_profiles": Text(
        "Profiles: a platform's hourly values at two or more depths (Copernicus "
        "Marine)",
        "Profile: godzinowe wartości platformy na dwóch lub więcej głębokościach "
        "(Copernicus Marine)",
    ),
    "series_build_dataset_help": Text(
        "Dataset whose series or profiles to build: key, slug or alias",
        "Zbiór, którego serię lub profile zbudować: klucz, slug albo alias",
    ),
    "profiles_read_description": Text(
        "Read one platform's profiles (obserwator-profile/1)",
        "Odczyt profili platformy (obserwator-profile/1)",
    ),
    "profiles_dataset_help": Text(
        "Dataset of profiles (eu.cmems.mooring_profiles, eu.cmems.adcp_profiles)",
        "Zbiór profili (eu.cmems.mooring_profiles, eu.cmems.adcp_profiles)",
    ),
    "profiles_read_station_help": Text(
        "Station code of the platform, e.g. CMEMS-DrogdenCU",
        "Kod stacji platformy, np. CMEMS-DrogdenCU",
    ),
    "profiles_read_variables_help": Text(
        "Variables to read (comma-separated ids of the dataset); every one by default",
        "Zmienne do odczytu (identyfikatory zbioru po przecinku); domyślnie wszystkie",
    ),
    "profiles_read_start_help": Text(
        "First UTC day (YYYY-MM-DD); no bound by default",
        "Pierwszy dzień UTC (RRRR-MM-DD); domyślnie bez ograniczenia",
    ),
    "profiles_read_end_help": Text(
        "Last UTC day (YYYY-MM-DD); no bound by default",
        "Ostatni dzień UTC (RRRR-MM-DD); domyślnie bez ograniczenia",
    ),
    "profiles_read_rule": Text(
        "The profiles are built by series build of the profile dataset, one version "
        "per month; only QC flags 1 and 2 give a value, every flag stays beside it",
        "Profile buduje series build zbioru profili, jedna wersja na miesiąc; wartość "
        "dają tylko flagi QC 1 i 2, każda flaga zostaje obok niej",
    ),
    "profiles_read_check": Text(
        "The profiles of {station} in {dataset} are read from the data root: {months}",
        "Profile {station} w {dataset} zostaną odczytane z magazynu danych: {months}",
    ),
    "meaning_kind_archive": Text(
        "Stored version of a source archive", "Zapisana wersja archiwum źródłowego"
    ),
    "meaning_kind_raw": Text(
        "Raw root: downloaded archives, station sources and PMAXTP cells "
        "(obserwator-store.json)",
        "Katalog surowy: pobrane archiwa, źródła stacji i komórki PMAXTP "
        "(obserwator-store.json)",
    ),
    "meaning_kind_data": Text(
        "Data root: series, station catalogs and analyses built from a raw root "
        "(obserwator-data.json)",
        "Katalog danych: szeregi, katalogi stacji i analizy zbudowane z katalogu "
        "surowego (obserwator-data.json)",
    ),
    "meaning_kind_analyses": Text(
        "Stored version of the analyses of a provider's stations",
        "Zapisana wersja analiz stacji dostawcy",
    ),
    "meaning_kind_catchments": Text(
        "Stored version of the catchments of a provider's gauges (CAMELS-PL, CAMELS-CZ)",
        "Zapisana wersja zlewni wodowskazów dostawcy (CAMELS-PL, CAMELS-CZ)",
    ),
    "meaning_kind_profiles": Text(
        "Stored version of a month of a platform's profiles",
        "Zapisana wersja miesiąca profili platformy",
    ),
    "meaning_kind_series": Text(
        "Stored version of a normalized series",
        "Zapisana wersja znormalizowanej serii",
    ),
    "meaning_kind_catalog": Text(
        "Stored version of a station catalog", "Zapisana wersja katalogu stacji"
    ),
    "meaning_kind_pmaxtp": Text(
        "Stored version of a PMAXTP grid cell", "Zapisana wersja komórki siatki PMAXTP"
    ),
    "meaning_kind_observation": Text(
        "Source signal recorded without a new version (same content)",
        "Sygnał źródła zapisany bez nowej wersji (ta sama treść)",
    ),
    "meaning_kind_problem": Text(
        "Problem found in the store, e.g. a missing sidecar",
        "Problem wykryty w magazynie, np. brak sidecara",
    ),
    "meaning_params_h": Text("Water level [cm]", "Stan wody [cm]"),
    "meaning_params_q": Text("Flow [m3/s]", "Przepływ [m3/s]"),
    "meaning_params_t": Text("Water temperature [°C]", "Temperatura wody [°C]"),
    "meaning_source_live": Text(
        "The providers' station lists, read live",
        "Listy stacji dostawców, czytane na bieżąco",
    ),
    "meaning_source_store": Text(
        "The current station catalogs of the data root",
        "Bieżące katalogi stacji katalogu danych",
    ),
    "meaning_method_pot": Text(
        "Peaks over threshold", "Metoda przewyższeń progu (POT)"
    ),
    "meaning_method_amp": Text(
        "Annual maximum precipitation", "Metoda maksimów rocznych (AMP)"
    ),
    "meaning_format_csv": Text(
        "Comma-separated values with a header row",
        "Wartości rozdzielone przecinkami, z wierszem nagłówka",
    ),
    "meaning_format_json": Text("One JSON document", "Jeden dokument JSON"),
    "meaning_format_jsonl": Text(
        "One JSON object per line", "Jeden obiekt JSON w każdym wierszu"
    ),
    "meaning_format_parquet": Text(
        "A typed Parquet file (needs output)",
        "Plik Parquet z typami kolumn (wymaga output)",
    ),
    "meaning_format_gpkg": Text(
        "A GeoPackage (OGC, SQLite) with the layer catchments (needs output)",
        "GeoPackage (OGC, SQLite) z warstwą catchments (wymaga output)",
    ),
    "meaning_format_geojson": Text(
        "An RFC 7946 GeoJSON FeatureCollection",
        "Kolekcja GeoJSON FeatureCollection (RFC 7946)",
    ),
    "meaning_format_agents": Text(
        "AGENTS.md: the guide for coding agents",
        "AGENTS.md: przewodnik dla agentów programistycznych",
    ),
    "meaning_format_llms": Text(
        "llms.txt: the index for language models",
        "llms.txt: indeks dla modeli językowych",
    ),
    "meaning_year_type_hydrological": Text(
        "Hydrological year: November to October",
        "Rok hydrologiczny: od listopada do października",
    ),
    "meaning_year_type_calendar": Text(
        "Calendar year: January to December",
        "Rok kalendarzowy: od stycznia do grudnia",
    ),
    "meaning_year_type_both": Text(
        "No column year: hydro_year and calendar_year say it (a half-year series has "
        "hydro_year alone); the files are obserwator-series-csv/2 and "
        "obserwator-series-export/2",
        "Bez kolumny year: mówią o niej hydro_year i calendar_year (szereg półroczny "
        "ma samo hydro_year); pliki to obserwator-series-csv/2 i "
        "obserwator-series-export/2",
    ),
    "meaning_lang_en": Text("English", "angielski"),
    "meaning_lang_pl": Text("Polish", "polski"),
    "meaning_program_ras": Text(
        "The program HEC-RAS (6.6, 7.0)", "Program HEC-RAS (6.6, 7.0)"
    ),
    "meaning_program_hms": Text("The program HEC-HMS (4.14)", "Program HEC-HMS (4.14)"),
    "meaning_form_table": Text(
        "Tab-separated values to paste into the program's editor",
        "Wartości rozdzielone tabulatorami do wklejenia w edytorze programu",
    ),
    "meaning_form_dss": Text(
        "A HEC-DSS 7 file in a ZIP with ATTRIBUTION.txt",
        "Plik HEC-DSS 7 w archiwum ZIP z ATTRIBUTION.txt",
    ),
    "meaning_stage_elevation": Text(
        "Metres in the datum of the gauge zero: H plus the zero",
        "Metry w układzie zera wodowskazu: H plus zero",
    ),
    "meaning_stage_gauge": Text(
        "Metres above the gauge zero, no elevation",
        "Metry nad zerem wodowskazu, nie rzędna",
    ),
    "meaning_resolution_daily": Text("Daily values", "Wartości dobowe"),
    "meaning_resolution_annual": Text(
        "Annual maxima of an analysis", "Maksima roczne analizy"
    ),
    "meaning_tz_utc": Text(
        "UTC, as every time of Obserwator", "UTC, jak każdy czas Obserwatora"
    ),
    "meaning_tz_utc_plus_one": Text(
        "UTC+01:00 without summer time (an hourly series only)",
        "UTC+01:00 bez czasu letniego (tylko szereg godzinowy)",
    ),
    # The labels of the options (``label`` of ``commands schema``).
    "label_kind": Text("Kind", "Rodzaj"),
    "label_provider": Text("Provider", "Dostawca danych"),
    "label_limit": Text("Page size", "Liczba wierszy na stronie"),
    "label_cursor": Text("Next page", "Następna strona"),
    "label_dataset": Text("Dataset", "Zbiór danych"),
    "label_datasets": Text("Datasets", "Zbiory danych"),
    "label_years": Text("Years", "Lata"),
    "label_last_years": Text("Number of last years", "Liczba ostatnich lat"),
    "label_months": Text("Months", "Miesiące"),
    "label_params": Text("Parameters", "Parametry"),
    "label_stations": Text("Stations", "Stacje"),
    "label_station": Text("Station", "Stacja"),
    "label_station_name": Text("Station name", "Nazwa stacji"),
    "label_release": Text("Release", "Wydanie zbioru"),
    "label_output_dir": Text("Output directory", "Katalog plików wynikowych"),
    "label_output": Text("Output file", "Plik wynikowy"),
    "label_format": Text("File format", "Format pliku"),
    "label_force": Text("Replace existing files", "Zastąp istniejące pliki"),
    "label_root": Text("Store directory", "Katalog magazynu"),
    "label_raw_root": Text("Raw data directory", "Katalog surowych danych"),
    "label_kartograf_root": Text(
        "Kartograf's store directory", "Katalog magazynu Kartografa"
    ),
    "label_query": Text("Text to find", "Szukany tekst"),
    "label_source": Text("Source of the list", "Źródło listy"),
    "label_bbox": Text("Area", "Obszar"),
    "label_series": Text(
        "Name the series of each station", "Podaj szeregi każdej stacji"
    ),
    "label_user_locations_file": Text(
        "File of station locations", "Plik z położeniem stacji"
    ),
    "label_variables": Text("Variables", "Zmienne"),
    "label_variable": Text("Variable", "Zmienna"),
    "label_main_only": Text("Main stations only", "Tylko stacje główne"),
    "label_latitude": Text("Latitude", "Szerokość geograficzna"),
    "label_longitude": Text("Longitude", "Długość geograficzna"),
    "label_method": Text("Method", "Metoda"),
    "label_ind_x": Text("Column of the grid", "Kolumna siatki"),
    "label_ind_y": Text("Row of the grid", "Wiersz siatki"),
    "label_version_path": Text("Version to read", "Wersja do odczytu"),
    "label_contents": Text("Name the versions in use", "Podaj wersje w użyciu"),
    "label_plan": Text("Plan file", "Plik planu"),
    "label_start": Text("First day", "Pierwszy dzień"),
    "label_end": Text("Last day", "Ostatni dzień"),
    "label_pace_until": Text(
        "Spread the requests until", "Rozłóż zapytania do godziny"
    ),
    "label_pace_min": Text(
        "Spread the requests over (min)", "Rozłóż zapytania na czas (min)"
    ),
    "label_dns_wait_min": Text(
        "Wait for the network (min)", "Czekaj na sieć najwyżej (min)"
    ),
    "label_provider_file": Text("Provider file", "Plik dostawcy"),
    "label_staging_dir": Text(
        "Directory of the capture", "Katalog przechwyconych danych"
    ),
    "label_year_type": Text("Kind of year", "Rodzaj roku"),
    "label_program": Text("Program", "Program obliczeniowy"),
    "label_form": Text("Form of the result", "Postać wyniku"),
    "label_stage": Text("Stage reference", "Odniesienie stanu wody"),
    "label_tz": Text("Time zone", "Strefa czasowa"),
    "label_resolution": Text("Values", "Wartości"),
    "label_analysis": Text("Analysis", "Analiza"),
    "label_analyses": Text("Analyses", "Analizy"),
    "label_options": Text("Settings of the analysis", "Ustawienia analizy"),
    "label_workers": Text("Processes at a time", "Liczba procesów naraz"),
    "label_lang": Text("Language", "Język"),
    "label_command": Text("Command", "Polecenie"),
    "label_inject": Text("File to put the text into", "Plik, do którego wstawić tekst"),
}
