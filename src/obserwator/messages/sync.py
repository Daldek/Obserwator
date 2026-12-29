"""Messages of ``store/sync.py``."""

from obserwator.messages import Text

MESSAGES = {
    "parameter_datasets_must_list_dataset": Text(
        "The parameter datasets must be a list of dataset keys",
        "Parametr datasets musi być listą kluczy zbiorów",
    ),
    "choose_least_one_dataset": Text(
        "Choose at least one dataset",
        "Wybierz co najmniej jeden zbiór",
    ),
    "dataset_keeps_no_archives": Text(
        "store sync keeps no source files of the dataset {dataset}; allowed: {allowed}",
        "store sync nie zapisuje plików źródłowych zbioru {dataset}; dozwolone: "
        "{allowed}",
    ),
    "imgw_archives_cover_whole": Text(
        "The IMGW-PIB archives cover the whole country; the option stations applies "
        "only to station datasets (ČHMÚ, the IMGW-PIB synop archives)",
        "Archiwa IMGW-PIB obejmują cały kraj; opcja stations dotyczy wyłącznie "
        "zbiorów stacji (ČHMÚ, archiwa synop IMGW-PIB)",
    ),
    "imgw_datasets_need_option": Text(
        "The IMGW-PIB datasets need the option years",
        "Zbiory IMGW-PIB wymagają opcji years",
    ),
    "datasets_need_option_stations_station": Text(
        "The datasets {keys} need the option stations: station codes (the source "
        "files cover single stations)",
        "Zbiory {keys} wymagają opcji stations: kodów stacji (pliki źródła obejmują "
        "pojedyncze stacje)",
    ),
    "option_months_does_not_apply": Text(
        "The option months does not apply to the datasets {keys}: the station files "
        "are not monthly",
        "Opcja months nie dotyczy zbiorów {keys}: pliki stacji nie są miesięczne",
    ),
    "option_months_station_month": Text(
        "The option months does not apply to the datasets {keys}: years chooses the "
        "month files, every published month of each year",
        "Opcja months nie dotyczy zbiorów {keys}: years wybiera pliki miesięczne, "
        "każdy opublikowany miesiąc każdego roku",
    ),
    "months_need_years": Text(
        "The datasets {keys} need the option years: the years (and months) choose "
        "their month files",
        "Zbiory {keys} wymagają opcji years: lata (i miesiące) wybierają ich pliki "
        "miesięczne",
    ),
    "one_call_covers_datasets_one": Text(
        "One call covers datasets of one kind: national IMGW-PIB archives (without "
        "the option stations), IMGW-PIB's telemetry (without stations), the IMGW-PIB "
        "synop station archives (stations optional), ČHMÚ station files (with the "
        "option stations) or the month files of Gdańskie Wody (with the option "
        "years); given {names}",
        "Jedno wywołanie obejmuje zbiory jednego rodzaju: archiwa krajowe IMGW-PIB "
        "(bez opcji stations), telemetrię IMGW-PIB (bez stations), archiwa stacji "
        "synoptycznych IMGW-PIB (stations opcjonalne), pliki stacji ČHMÚ (z opcją "
        "stations) albo pliki miesięczne Gdańskich Wód (z opcją years); podano "
        "{names}",
    ),
    "plan_must_written_outside_store": Text(
        "The plan must be written outside the store: {target}",
        "Plan musi być zapisany poza magazynem: {target}",
    ),
    "directory_plan_file_does_not": Text(
        "The directory of the plan file does not exist: {parent}",
        "Katalog pliku planu nie istnieje: {parent}",
    ),
    "give_plan_selectors_datasets_years": Text(
        "Give a plan or the selectors datasets/years/last_years/months/stations/"
        "start/end/pace_until/{pace}/release, not both",
        "Podaj plan albo selektory datasets/years/last_years/months/stations/"
        "start/end/pace_until/{pace}/release, nie oba naraz",
    ),
    "without_plan_parameter_datasets_required": Text(
        "Without a plan the parameter datasets is required",
        "Bez planu wymagany jest parametr datasets",
    ),
    "plan_concerns_another_store": Text(
        "The plan concerns another store: {root}",
        "Plan dotyczy innego magazynu: {root}",
    ),
    "no_comparable_header": Text(
        "no comparable ETag/Last-Modified header",
        "brak porównywalnego nagłówka ETag/Last-Modified",
    ),
    "no_comparable_signal": Text(
        "no comparable signal",
        "brak porównywalnego sygnału",
    ),
    "station_no_files": Text(
        "station {code}: no files of the dataset {key} at the source",
        "stacja {code}: brak plików zbioru {key} u źródła",
    ),
    "listing_without_dataset_files": Text(
        "Unreadable listing {base_url}{directory}/: no files of the dataset {key}",
        "Nieczytelny listing {base_url}{directory}/: brak plików zbioru {key}",
    ),
    "folder_unpublished": Text(
        "folder {directory}: not published, no files of the dataset {key}",
        "folder {directory}: nieopublikowany, brak plików zbioru {key}",
    ),
    "folder_error": Text(
        "folder {directory} of the server: {error}",
        "folder {directory} serwera: {error}",
    ),
    "station_error": Text(
        "station {code}: {error}",
        "stacja {code}: {error}",
    ),
    "stations_listing_failed": Text(
        "{key}: {error} (without the listing no station's files can be named)",
        "{key}: {error} (bez listingu nie można wskazać plików żadnej stacji)",
    ),
    "skipped_sync_from_plan": Text(
        "{server_path}: {error}; skipped while syncing from the plan",
        "{server_path}: {error}; pominięto przy synchronizacji z planu",
    ),
    "download_and_compare": Text(
        "{server_path}: {error}; the file is downloaded and its SHA-256 compared",
        "{server_path}: {error}; pobieranie i porównanie sumy SHA-256",
    ),
    "stale_plan": Text(
        "{server_path}: the server headers changed since the plan was checked",
        "{server_path}: nagłówki serwera zmieniły się od sprawdzenia planu",
    ),
    "known_damaged_file": Text(
        "{path}: {problem}; the provider's file is known to be damaged, so the run "
        "does not end partial because of it",
        "{path}: {problem}; o uszkodzeniu tego pliku dostawcy wiadomo, więc przebieg nie "
        "kończy się przez niego częściowo",
    ),
    "timeout_waiting_for_server": Text(
        "Timed out waiting for the {source} server: {reason}",
        "Przekroczono czas odpowiedzi serwera {source}: {reason}",
    ),
    "http_error": Text(
        "HTTP error {status}: {url}",
        "Błąd HTTP {status}: {url}",
    ),
    "connection_error": Text(
        "Connection error to {source}: {reason}",
        "Błąd połączenia z {source}: {reason}",
    ),
    "plain_needs_years": Text(
        "The datasets {keys} need the option years in plain mode: the store reads "
        "the years from the server listing, a plain write does not",
        "Zbiory {keys} wymagają w trybie plain opcji years: magazyn czyta lata z "
        "listingu serwera, zwykły zapis go nie używa",
    ),
    "store_only_option": Text(
        "The option {name} acts on versions of a store: it is valid only with "
        "root, not with output_dir",
        "Opcja {name} działa na wersjach magazynu: jest ważna tylko z root, nie z "
        "output_dir",
    ),
    "station_sources_alone": Text(
        "Station sources (station lists and station metadata, *_stations, *_now and "
        "pl.imgw.*_details) are synchronized in a call of their own or beside the "
        "measurement datasets of their own provider, never beside another provider's",
        "Źródła stacji (listy i metadane stacji, *_stations, *_now i "
        "pl.imgw.*_details) synchronizuje osobne wywołanie albo wywołanie ze "
        "zbiorami pomiarowymi ich własnego dostawcy, nigdy innego dostawcy",
    ),
    "option_not_for_station_sources": Text(
        "The option {option} does not apply to station sources: each is one file of "
        "the whole country",
        "Opcja {option} nie dotyczy źródeł stacji: każde jest jednym plikiem całego "
        "kraju",
    ),
    "station_sources_store_only": Text(
        "Station sources are stored only in a store, where stations build reads them; "
        "give root, not output_dir",
        "Źródła stacji zapisuje się tylko w magazynie, gdzie czyta je stations build; "
        "podaj root, nie output_dir",
    ),
    "captures_alone": Text(
        "Capture datasets (*_current, *_operational, cz.chmu.hydro_recent) are sealed "
        "from the capture spool in a call of their own, without other datasets",
        "Zbiory zapisów (*_current, *_operational, cz.chmu.hydro_recent) zamyka z "
        "bufora zapisów osobne wywołanie, bez innych zbiorów",
    ),
    "option_not_for_captures": Text(
        "The option {option} does not apply to capture datasets: the closed UTC days "
        "of the spool are sealed (start and end choose them)",
        "Opcja {option} nie dotyczy zbiorów zapisów: zamykane są zakończone doby UTC "
        "bufora (wybierają je start i end)",
    ),
    "captures_store_only": Text(
        "Capture datasets are sealed only into a store; give root, not output_dir",
        "Zbiory zapisów zamyka się tylko w magazynie; podaj root, nie output_dir",
    ),
    "months_store_only": Text(
        "The month files of {keys} are stored only in a store: the station list its "
        "raw root holds names them; give root, not output_dir",
        "Pliki miesięczne zbiorów {keys} zapisuje się tylko w magazynie: wskazuje je "
        "lista stacji zapisana w surowym magazynie; podaj root, nie output_dir",
    ),
    "periods_store_only": Text(
        "The files of {keys} are stored only in a store: the station lists its raw "
        "root holds name them; give root, not output_dir",
        "Pliki zbiorów {keys} zapisuje się tylko w magazynie: wskazują je listy "
        "stacji zapisane w surowym magazynie; podaj root, nie output_dir",
    ),
    "publication_store_only": Text(
        "The tables {keys} are synchronized only into a store, whose check names the "
        "file the service publishes now; datasets download writes them as plain "
        "files; give root, not output_dir",
        "Tabele {keys} synchronizuje się tylko do magazynu, którego sprawdzenie "
        "wskazuje plik publikowany teraz przez serwis; jako zwykłe pliki zapisuje je "
        "datasets download; podaj root, nie output_dir",
    ),
    "option_not_for_publication": Text(
        "The option {option} does not apply to {keys}: the service publishes one "
        "file at a time, which the check names",
        "Opcja {option} nie dotyczy zbiorów {keys}: serwis publikuje jeden plik "
        "naraz, który wskazuje sprawdzenie",
    ),
    "publication_not_named": Text(
        "{key}: {error} (the file the service publishes now could not be named)",
        "{key}: {error} (nie udało się wskazać pliku publikowanego teraz przez serwis)",
    ),
    "publication_no_signal": Text(
        "no freshness signal: store sync downloads the file the service publishes "
        "now and compares its content with the current version",
        "brak sygnału aktualności: store sync pobiera plik publikowany teraz przez "
        "serwis i porównuje jego treść z bieżącą wersją",
    ),
    "publication_moved": Text(
        "{server_path}: the service publishes {published} now; nothing written, the "
        "next check names it",
        "{server_path}: serwis publikuje teraz {published}; nic nie zapisano, "
        "następne sprawdzenie go wskaże",
    ),
    "not_captured": Text(
        "{server_path}: not captured, and the service no longer publishes it; only "
        "{provider} can give it now (on request)",
        "{server_path}: nie pobrano, a serwis już go nie publikuje; teraz może go "
        "udostępnić tylko {provider} (na wniosek)",
    ),
    "pace_until_not_harvested": Text(
        "{option} harvests one dataset of pl.imgw.hydro_operational, "
        "cz.chmu.hydro_recent, pl.pig.groundwater_operational and "
        "pl.pig.groundwater_logger in a call; given {keys}",
        "{option} pobiera jeden zbiór spośród pl.imgw.hydro_operational, "
        "cz.chmu.hydro_recent, pl.pig.groundwater_operational i "
        "pl.pig.groundwater_logger na wywołanie; podano {keys}",
    ),
    "pace_exclusive": Text(
        "Give pace_until (a local time) or {pace} (a duration), not both",
        "Podaj pace_until (czas lokalny) albo {pace} (czas trwania), nie oba",
    ),
    "minutes_invalid": Text(
        "Invalid {option} {value!r}: expected a whole number of minutes from 0 to "
        "{maximum}",
        "Niepoprawne {option} {value!r}: oczekiwano całkowitej liczby minut od 0 do "
        "{maximum}",
    ),
    "pace_to_time": Text("until {until}", "do {until}"),
    "pace_over_minutes": Text("over {minutes} minutes", "w ciągu {minutes} minut"),
    "harvest_planned": Text(
        "{dataset}: its source is asked for the UTC days {start} to {end} "
        "({stations}), spread {pace}, before its spool is sealed with today's day",
        "{dataset}: źródło jest pytane o doby UTC od {start} do {end} ({stations}) z "
        "odstępami {pace}, zanim bufor zostanie zamknięty razem z dobą dzisiejszą",
    ),
    "harvest_watermark_planned": Text(
        "{dataset}: its source is asked for every row after the last OBJECTID the raw "
        "root holds, or for the recent days where it holds none, spread {pace}, before "
        "its spool is sealed with today's day: {size}",
        "{dataset}: źródło jest pytane o każdy wiersz po ostatnim OBJECTID zapisanym "
        "w surowym magazynie, a gdy nie ma tam żadnego, o ostatnie dni, z odstępami "
        "{pace}, zanim bufor zostanie zamknięty razem z dobą dzisiejszą: {size}",
    ),
    "harvest_backfill_planned": Text(
        "{dataset}: its source is asked for the rows older than the oldest one held, "
        "newest first, back to {start}, until the time given is up; the next run goes on "
        "from there: {size}",
        "{dataset}: źródło jest pytane o wiersze starsze od najstarszego zapisanego, od "
        "najnowszych, aż do {start}, dopóki nie minie podany czas; następny przebieg "
        "ruszy dalej od tego miejsca: {size}",
    ),
    "harvest_size": Text(
        "{rows} rows, about {requests} requests, at least {time} at {spacing} s apart",
        "wierszy: {rows}, zapytań: około {requests}, co najmniej {time} przy "
        "odstępie {spacing} s",
    ),
    "harvest_size_unknown": Text(
        "how many rows is not known, the source did not answer ({reason})",
        "nie wiadomo, ile wierszy, bo źródło nie odpowiedziało ({reason})",
    ),
    "harvest_resumed_beyond_reach": Text(
        "{dataset}: the last whole harvest the raw root records ends on {last}, more "
        "than {days} days back; the days before {earliest} are beyond the source's "
        "reach and are not asked",
        "{dataset}: ostatni pełny pobór zapisany w surowym magazynie kończy się "
        "{last}, ponad {days} dni wstecz; doby przed {earliest} są poza zasięgiem "
        "źródła i nie są pobierane",
    ),
    "last_years_exclusive": Text(
        "Give years or last_years, not both",
        "Podaj years albo last_years, nie oba",
    ),
    "last_years_invalid": Text(
        "Invalid last_years {value!r}: expected a whole number of years from 1 to "
        "{maximum}",
        "Niepoprawne last_years {value!r}: oczekiwano całkowitej liczby lat od 1 do "
        "{maximum}",
    ),
    "dns_resolved": Text(
        "{host} resolves after {seconds} s of waiting",
        "{host} jest rozwiązywany po {seconds} s oczekiwania",
    ),
    "dns_unresolved": Text(
        "{host} does not resolve after {minutes} min of waiting; the run goes on and "
        "its requests to it fail",
        "{host} nie jest rozwiązywany po {minutes} min oczekiwania; przebieg trwa "
        "dalej, a jego zapytania tam kończą się błędem",
    ),
    "option_not_for_watermark": Text(
        "The option {option} does not apply to {dataset}: its harvest asks for every "
        "row after the last OBJECTID the raw root holds, whatever days and stations "
        "they cover",
        "Opcja {option} nie dotyczy zbioru {dataset}: jego pobór prosi o każdy wiersz "
        "po ostatnim OBJECTID zapisanym w surowym magazynie, niezależnie od dób i "
        "stacji, których dotyczy",
    ),
    "day_not_date": Text(
        "The option {name} must be a date (YYYY-MM-DD), not {value!r}",
        "Opcja {name} musi być datą (RRRR-MM-DD), a nie {value!r}",
    ),
    "day_not_closed": Text(
        "{name}: the UTC day {day} is not over yet; the last closed day is {last}",
        "{name}: doba UTC {day} jeszcze się nie skończyła; ostatnia zakończona doba "
        "to {last}",
    ),
    "end_before_start": Text(
        "The last day {end} is before the first day {start}",
        "Ostatni dzień {end} jest przed pierwszym dniem {start}",
    ),
    "harvest_reach": Text(
        "A harvest reaches at most {days} days back: the first day {start} is before "
        "{earliest}",
        "Pobór sięga najwyżej {days} dni wstecz: pierwszy dzień {start} jest przed "
        "{earliest}",
    ),
    "days_only_for_captures": Text(
        "The options start and end choose the UTC days of capture datasets only; "
        "given {keys}",
        "Opcje start i end wybierają doby UTC wyłącznie zbiorów zapisów; podano {keys}",
    ),
    "sync_locked": Text(
        "Another store sync holds the lock {path}: waited {seconds} s",
        "Inny store sync trzyma blokadę {path}: czekano {seconds} s",
    ),
    "harvest_every": Text(
        "every station of its list",
        "każda stacja z jego listy",
    ),
    "station_source_no_signal": Text(
        "no stable freshness signal: the answer or its envelope is regenerated, so "
        "store sync downloads it and compares the content",
        "brak stabilnego sygnału aktualności: odpowiedź lub jej koperta jest "
        "generowana na nowo, więc store sync ją pobiera i porównuje treść",
    ),
    "station_source_listing": Text(
        "{key}: {error} (the listing does not name the newest file)",
        "{key}: {error} (listing nie wskazuje najnowszego pliku)",
    ),
    "no_file_in_listing": Text(
        "no file of the dataset in the listing",
        "brak pliku zbioru w listingu",
    ),
}
