"""The GUI server's own texts: its start, its errors and the notices of its answers."""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    "server.needs_extra": Text(
        "The GUI needs the gui extra (Starlette, uvicorn, pyarrow): cannot import {module}",
        "GUI potrzebuje dodatku gui (Starlette, uvicorn, pyarrow): nie można zaimportować {module}",
    ),
    # The base maps of the map (gui/_basemaps.py, ADR-040): a setting the GUI cannot use
    # stops it at start; a deprecated one is translated with a warning
    "server.unknown_basemap": Text(
        "{option} names the base map {value}, which Nogat's catalogue does not hold; "
        "its base maps are {known}",
        "{option} wskazuje podkład {value}, którego nie ma w katalogu Nogata; jego "
        "podkłady to {known}",
    ),
    "server.bad_basemaps": Text(
        "basemaps is a list of ids of Nogat's catalogue ({known}), [] for none, or "
        "those ids joined by commas in a variable; it is {value}",
        "basemaps to lista identyfikatorów katalogu Nogata ({known}), [] bez "
        "podkładu, albo te identyfikatory rozdzielone przecinkami w zmiennej "
        "środowiskowej; jest {value}",
    ),
    "server.bad_basemap_mirrors": Text(
        "basemap_mirrors is a table of nogat.toml giving the id of a base map the http "
        "or https address of the deployment's copy, e.g. basemap_mirrors = "
        '{{ openfreemap = "https://tiles.example.org/planet" }}; it holds {value}',
        "basemap_mirrors to tabela w nogat.toml, która identyfikatorowi podkładu "
        "przypisuje adres http albo https kopii wdrożenia, np. basemap_mirrors = "
        '{{ openfreemap = "https://kafle.example.org/planet" }}; zawiera {value}',
    ),
    "server.bad_basemap_url": Text(
        "The basemap address {url} is not an http or https URL; gui_basemap_url is "
        "deprecated: set basemaps and basemap_mirrors in nogat.toml instead",
        "Adres mapy podkładowej {url} nie jest adresem http ani https; gui_basemap_url "
        "jest przestarzałe: ustaw zamiast niego basemaps i basemap_mirrors w nogat.toml",
    ),
    "server.basemap_url_none": Text(
        "gui_basemap_url = {value} is deprecated and read as basemaps = []; set "
        "basemaps and basemap_mirrors in [nogat] or [obserwator] of nogat.toml "
        "instead, gui_basemap_url goes in the next major version",
        "gui_basemap_url = {value} jest przestarzałe i odczytane jako basemaps = []; "
        "ustaw zamiast niego basemaps i basemap_mirrors w [nogat] albo [obserwator] "
        "pliku nogat.toml, gui_basemap_url zniknie w następnej wersji głównej",
    ),
    "server.basemap_url_default": Text(
        "gui_basemap_url = {value} is deprecated and changes nothing: that address is "
        "the catalogue's base map openfreemap; remove it, set basemaps and "
        "basemap_mirrors in nogat.toml where needed, gui_basemap_url goes in the next "
        "major version",
        "gui_basemap_url = {value} jest przestarzałe i niczego nie zmienia: ten adres "
        "to podkład openfreemap z katalogu; usuń je, w razie potrzeby ustaw basemaps i "
        "basemap_mirrors w nogat.toml, gui_basemap_url zniknie w następnej wersji "
        "głównej",
    ),
    "server.basemap_url_mirror": Text(
        "gui_basemap_url = {value} is deprecated and read as basemap_mirrors = "
        "{{ openfreemap = {value} }}, a copy of OpenFreeMap; set basemaps and "
        'basemap_mirrors in nogat.toml instead (basemaps = ["openfreemap"] offers '
        "that copy alone), gui_basemap_url goes in the next major version",
        "gui_basemap_url = {value} jest przestarzałe i odczytane jako basemap_mirrors "
        "= {{ openfreemap = {value} }}, kopia OpenFreeMap; ustaw zamiast niego "
        'basemaps i basemap_mirrors w nogat.toml (basemaps = ["openfreemap"] oferuje '
        "tylko tę kopię), gui_basemap_url zniknie w następnej wersji głównej",
    ),
    "server.basemap_url_overridden": Text(
        "gui_basemap_url = {value} is deprecated and ignored: {key} is set and wins; "
        "remove gui_basemap_url and keep basemaps and basemap_mirrors",
        "gui_basemap_url = {value} jest przestarzałe i pominięte: ustawione {key} ma "
        "pierwszeństwo; usuń gui_basemap_url i zostaw basemaps oraz basemap_mirrors",
    ),
    "server.basemap_attribution_ignored": Text(
        "gui_basemap_attribution is deprecated and ignored: the catalogue gives each "
        "base map's credit; remove it, set basemaps and basemap_mirrors in nogat.toml "
        "where needed",
        "gui_basemap_attribution jest przestarzałe i pominięte: katalog podaje źródło "
        "każdego podkładu; usuń je, w razie potrzeby ustaw basemaps i basemap_mirrors "
        "w nogat.toml",
    ),
    "server.bad_host": Text(
        "Cannot listen on {host}: {reason}", "Nie można nasłuchiwać na {host}: {reason}"
    ),
    "server.port_in_use": Text(
        "Port {port} of {host} is in use; stop the program that uses it or choose "
        "another with --port.",
        "Port {port} adresu {host} jest zajęty; zatrzymaj program, który go używa, "
        "albo wybierz inny opcją --port.",
    ),
    "server.no_name": Text(
        "This GUI is public ([nogat.operator]) but nogat.toml names no address of it: it "
        "answers only at localhost and at IP addresses. Give obserwator in [nogat.gui] "
        "or allowed_hosts (OBSERWATOR_ALLOWED_HOSTS)",
        "To GUI jest publiczne ([nogat.operator]), a nogat.toml nie podaje jego adresu: "
        "odpowiada tylko pod localhost i pod adresami IP. Podaj obserwator w [nogat.gui] "
        "albo allowed_hosts (OBSERWATOR_ALLOWED_HOSTS)",
    ),
    "server.gui_dir_in_root": Text(
        "The GUI keeps its own files in {gui_dir}, which overlaps the data root "
        "{root}: it writes none of them (no statistics, no reports, records of use "
        "in memory only). Serve a root outside {gui_dir} or set another data_dir.",
        "GUI trzyma własne pliki w {gui_dir}, który pokrywa się z katalogiem danych "
        "{root}: nie zapisuje żadnego z nich (bez statystyk i zgłoszeń, zapisy użycia "
        "danych tylko w pamięci). Wskaż katalog danych poza {gui_dir} albo ustaw inny "
        "data_dir.",
    ),
    "server.root_not_kept": Text(
        "What was read of the data root was not kept for the next start, which reads all "
        "of it again: {reason}",
        "Odczyt katalogu danych nie został zachowany na następny start, który odczyta "
        "go całego od nowa: {reason}",
    ),
    "server.root_not_prepared": Text(
        "The reading of the data root was not kept: the directory {path} cannot be "
        "written or lies in the data root. Set cache_dir (OBSERWATOR_CACHE_DIR).",
        "Odczyt katalogu danych nie został zachowany: do katalogu {path} nie można pisać "
        "albo leży on w katalogu danych. Ustaw cache_dir (OBSERWATOR_CACHE_DIR).",
    ),
    "server.upstream_records": Text(
        "IMGW-PIB {source}: answered in {duration_ms} ms, {records} records",
        "IMGW-PIB {source}: odpowiedź w {duration_ms} ms, rekordów: {records}",
    ),
    "server.upstream_ok": Text(
        "IMGW-PIB {source}: answered in {duration_ms} ms",
        "IMGW-PIB {source}: odpowiedź w {duration_ms} ms",
    ),
    "server.upstream_failed": Text(
        "IMGW-PIB {source}: failed after {duration_ms} ms, {code}: {reason}",
        "IMGW-PIB {source}: błąd po {duration_ms} ms, {code}: {reason}",
    ),
    # The live tail of a station's chart in „teraz” (ADR-030's step O6), of either provider
    "server.tail_hours": Text(
        "{provider} live tail: answered in {duration_ms} ms, {hours} hours",
        "{provider} ostatnie godziny: odpowiedź w {duration_ms} ms, godzin: {hours}",
    ),
    "server.tail_failed": Text(
        "{provider} live tail: failed after {duration_ms} ms, {code}: {reason}",
        "{provider} ostatnie godziny: błąd po {duration_ms} ms, {code}: {reason}",
    ),
    "errors.bad_parameter": Text(
        "Invalid value of {option}: {value}", "Niepoprawna wartość {option}: {value}"
    ),
    "errors.no_analysis": Text(
        "There is no analysis {analysis}.", "Nie ma analizy {analysis}."
    ),
    "errors.no_stored_analyses": Text(
        "The data root holds no analyses of the station {station}.",
        "Katalog danych nie ma zapisanych analiz stacji {station}.",
    ),
    "errors.analysis_not_stored": Text(
        "The data root holds no analysis {analysis} of the station {station}.",
        "Katalog danych nie ma zapisanej analizy {analysis} stacji {station}.",
    ),
    # A table of the station panel as a CSV file (POST api/files/table/{code}, _tables.py)
    "errors.table_forbidden": Text(
        "A table is made into a file only for this site's own page.",
        "Plik tabeli powstaje tylko dla strony tego serwisu.",
    ),
    "errors.table_content_type": Text(
        "A table must be sent as application/json.",
        "Tabela musi być wysłana jako application/json.",
    ),
    "errors.table_too_large": Text(
        "The table is too large (at most {limit} KiB).",
        "Tabela jest za duża (najwyżej {limit} KiB).",
    ),
    "errors.table_file_too_large": Text(
        "The file of this table would be too large (at most {limit} KiB).",
        "Plik tej tabeli byłby za duży (najwyżej {limit} KiB).",
    ),
    "errors.invalid_host": Text(
        "This GUI does not answer at the name “{host}”. Its operator gives its address "
        "as obserwator in [nogat.gui] of nogat.toml, or lists the name in allowed_hosts "
        "(OBSERWATOR_ALLOWED_HOSTS).",
        "To GUI nie odpowiada pod nazwą „{host}”. Operator podaje jego adres jako "
        "obserwator w [nogat.gui] pliku nogat.toml albo wpisuje nazwę do allowed_hosts "
        "(OBSERWATOR_ALLOWED_HOSTS).",
    ),
    "errors.body_timeout": Text(
        "The request did not arrive whole within {seconds} s.",
        "Żądanie nie dotarło w całości w ciągu {seconds} s.",
    ),
    "errors.pmaxtp_limit": Text(
        "Too many new points of PMAXTP. Try again in {seconds} s.",
        "Zbyt wiele nowych punktów PMAXTP. Spróbuj ponownie za {seconds} s.",
    ),
    "errors.pmaxtp_stood_in": Text(
        "PMAXTP did not answer; an older kept answer was served",
        "PMAXTP nie odpowiedziało; podano starszą, zachowaną odpowiedź",
    ),
    "errors.analysis_running": Text(
        "This analysis is still being computed. Ask again in {seconds} s.",
        "Ta analiza jeszcze się liczy. Spróbuj ponownie za {seconds} s.",
    ),
    "errors.analyses_busy": Text(
        "Too many analyses wait to be computed. Try again in {seconds} s.",
        "Zbyt wiele analiz czeka na obliczenie. Spróbuj ponownie za {seconds} s.",
    ),
    "errors.table_not_json": Text(
        "The table is not valid JSON.", "Tabela nie jest poprawnym JSON-em."
    ),
    "errors.table_bad_shape": Text(
        'A table is {{"table": id, "analyses": [ids], "datasets": [keys], "columns": '
        '[names], "rows": [[cells]]}} without other fields.',
        'Tabela to {{"table": id, "analyses": [identyfikatory], "datasets": [klucze], '
        '"columns": [nazwy], "rows": [[komórki]]}} bez innych pól.',
    ),
    "errors.table_bad_id": Text(
        "A table's id has 1 to 80 letters, digits, dots, underscores and hyphens and "
        "starts with a letter or a digit; it is {value}.",
        "Identyfikator tabeli ma od 1 do 80 liter, cyfr, kropek, podkreślników i "
        "łączników i zaczyna się literą albo cyfrą; jest {value}.",
    ),
    "errors.table_no_source": Text(
        "A table names the analyses or the datasets its numbers come from.",
        "Tabela podaje analizy albo zbiory, z których pochodzą jej liczby.",
    ),
    "errors.table_bad_sources": Text(
        "The analyses and the datasets of a table are lists of at most {maximum} ids.",
        "Analizy i zbiory tabeli to listy najwyżej {maximum} identyfikatorów.",
    ),
    "errors.table_bad_columns": Text(
        "The columns of a table are 1 to {maximum} different names of at most {length} "
        "characters, none of them attribution or terms_notice.",
        "Kolumny tabeli to od 1 do {maximum} różnych nazw o najwyżej {length} znakach, "
        "żadna z nich attribution ani terms_notice.",
    ),
    "errors.table_bad_row_count": Text(
        "A table has 1 to {maximum} rows.", "Tabela ma od 1 do {maximum} wierszy."
    ),
    "errors.table_bad_row": Text(
        "Row {row} of the table is not a list of one cell per column, each empty (null), "
        "true, false, a finite number or a text of at most {length} characters.",
        "Wiersz {row} tabeli nie jest listą z jedną komórką na kolumnę, każdą pustą "
        "(null), true, false, skończoną liczbą albo tekstem o najwyżej {length} znakach.",
    ),
    "errors.no_station": Text(
        "There is no station {station} in the catalogs.",
        "W katalogach nie ma stacji {station}.",
    ),
    "errors.no_series": Text(
        "The station {station} has no series of {dataset}.",
        "Stacja {station} nie ma szeregu zbioru {dataset}.",
    ),
    "errors.no_dataset": Text(
        "There is no series of the dataset {dataset} in the data root.",
        "W katalogu danych nie ma szeregów zbioru {dataset}.",
    ),
    "errors.no_stations": Text(
        "The catalogs hold no station of the chosen provider and kind.",
        "Katalogi nie mają stacji wybranego dostawcy i rodzaju.",
    ),
    "errors.feedback_off": Text(
        "Reports are off on this server.",
        "Zgłaszanie uwag jest na tym serwerze wyłączone.",
    ),
    "errors.not_found": Text("Nothing here: {path}", "Nic tu nie ma: {path}"),
    "errors.method_not_allowed": Text(
        "The method {method} is not allowed here; allowed: {allowed}.",
        "Metoda {method} jest tu niedozwolona; dozwolone: {allowed}.",
    ),
    "errors.no_current": Text(
        "IMGW-PIB's current data are not available now.",
        "Dane bieżące IMGW-PIB są teraz niedostępne.",
    ),
    # No current data of a provider other than IMGW-PIB (ČHMÚ, a provider fed by files):
    # for ČHMÚ the words of 3.2.0, byte for byte
    "errors.no_current_provider": Text(
        "{provider}'s current data are not provided.",
        "Dane bieżące {provider} nie są udostępniane.",
    ),
    "errors.no_current_kind": Text(
        "Current data are given only for hydrological and meteorological stations.",
        "Dane bieżące są podawane tylko dla stacji hydrologicznych i "
        "meteorologicznych.",
    ),
    "errors.no_chart_kind": Text(
        "The chart of current measurements is drawn only for hydrological stations.",
        "Wykres pomiarów bieżących jest rysowany tylko dla stacji hydrologicznych.",
    ),
    "errors.no_chart_provider": Text(
        "{provider} gives no hourly series: there is no chart of current measurements.",
        "{provider} nie podaje szeregu godzinowego: nie ma wykresu pomiarów bieżących.",
    ),
    "errors.chart_private": Text(
        "The chart of the station {station} is not served by this server: its sources "
        "are private ([obserwator.capture]).",
        "Wykres stacji {station} nie jest udostępniany przez ten serwer: jego źródła "
        "są prywatne ([obserwator.capture]).",
    ),
    "errors.no_values": Text(
        "The chosen years hold no values of {variable}.",
        "W wybranych latach nie ma wartości {variable}.",
    ),
    "errors.stripes_no_years": Text(
        "The climate stripes of the station {station} need at least two years with an "
        "annual mean temperature.",
        "Paski klimatyczne stacji {station} potrzebują co najmniej dwóch lat ze średnią "
        "roczną temperatury.",
    ),
    "errors.stripes_no_normal": Text(
        "The normal of the annual mean temperature of the station {station} cannot be "
        "computed, not even over its whole record: the climate stripes have no centre.",
        "Normalnej średniej rocznej temperatury stacji {station} nie da się policzyć "
        "nawet z całego zapisu: paski klimatyczne nie mają środka skali.",
    ),
    "errors.stripes_no_spread": Text(
        "The annual mean temperatures of the station {station} do not vary: the climate "
        "stripes have no colour scale.",
        "Średnie roczne temperatury stacji {station} się nie różnią: paski klimatyczne "
        "nie mają skali kolorów.",
    ),
    "handoff.subject_daily": Text(
        "{station} — {variable}, daily values",
        "{station} — {variable}, wartości dobowe",
    ),
    "handoff.subject_annual": Text(
        "{station} — {variable}, annual maxima",
        "{station} — {variable}, maksima roczne",
    ),
}
