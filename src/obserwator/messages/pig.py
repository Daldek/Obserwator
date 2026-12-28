"""Messages of PIG-PIB's adapter (``providers/pl/pig.py``, ADR-035)."""

from obserwator.messages import Text

MESSAGES = {
    "no_option": Text(
        "The option {option} does not apply to the dataset {key}: PIG-PIB publishes "
        "its tables for the whole country, without stations or parameters",
        "Opcja {option} nie dotyczy zbioru {key}: PIG-PIB publikuje swoje tabele dla "
        "całego kraju, bez stacji i parametrów",
    ),
    "years_required": Text(
        "The dataset {key} needs the option years: its files are the calendar months "
        "of the readings, MWP_<YYYY-MM>.jsonl.gz",
        "Zbiór {key} wymaga opcji years: jego pliki to miesiące kalendarzowe "
        "pomiarów, MWP_<RRRR-MM>.jsonl.gz",
    ),
    "backfill_nothing_held": Text(
        "{dataset}: the raw root holds no harvest yet, so there is nothing to go back "
        "from; run it once without --start",
        "{dataset}: w katalogu surowym nie ma jeszcze żadnego poboru, więc nie ma od "
        "czego się cofać; uruchom go raz bez --start",
    ),
    "backfill_done": Text(
        "{dataset}: the older rows down to the day asked are all stored",
        "{dataset}: starsze wiersze aż do podanego dnia są zapisane",
    ),
    "backfill_left": Text(
        "{dataset}: about {requests} requests of older rows are left ({time}); the "
        "same command goes on from here",
        "{dataset}: zostało około {requests} zapytań o starsze wiersze ({time}); "
        "to samo polecenie ruszy dalej od tego miejsca",
    ),
    "one_file": Text(
        "The option {option} does not apply to the dataset {key}: PIG-PIB publishes "
        "it as one table, kept as one file",
        "Opcja {option} nie dotyczy zbioru {key}: PIG-PIB publikuje go jako jedną "
        "tabelę, zapisywaną jako jeden plik",
    ),
    "no_readings": Text(
        "PIG-PIB's readings table holds no rows now ({url}): nothing to name",
        "Tabela pomiarów PIG-PIB nie zawiera teraz wierszy ({url}): nie ma czego "
        "nazwać",
    ),
    "window_unexpected": Text(
        "PIG-PIB's readings span {first} to {last}, not one calendar month: the file "
        "is named by their first and last day ({name})",
        "Pomiary PIG-PIB obejmują okres od {first} do {last}, nie jeden miesiąc "
        "kalendarzowy: plik nazwano pierwszym i ostatnim dniem ({name})",
    ),
    "month_republished": Text(
        "PIG-PIB republished {name}: {changed} readings changed, {added} added, "
        "{removed} removed; the earlier version is kept",
        "PIG-PIB ponownie opublikował {name}: zmieniono {changed} pomiarów, dodano "
        "{added}, usunięto {removed}; wcześniejsza wersja pozostaje",
    ),
    "watermark_needs_root": Text(
        "The harvest of {dataset} asks for the rows after the last OBJECTID the raw "
        "root holds: it needs the raw root of a store sync",
        "Pobranie {dataset} prosi o wiersze po ostatnim OBJECTID zapisanym w "
        "repozytorium surowym: wymaga repozytorium surowego operacji store sync",
    ),
    "rows_removed": Text(
        "PIG-PIB's automatic measurements count {count} rows now, fewer than the "
        "{previous} of the harvest of {day}: rows were removed",
        "Automatyczne pomiary PIG-PIB liczą teraz {count} wierszy, mniej niż {previous} "
        "z pobrania z dnia {day}: wiersze usunięto",
    ),
    "hour_revised": Text(
        "{count} hours of PIG-PIB's automatic measurements had rows with different "
        "values in {month} (the later OBJECTID kept), e.g. point {point} at {hour}",
        "{count} godzin automatycznych pomiarów PIG-PIB miało w {month} wiersze o "
        "różnych wartościach (zachowano późniejszy OBJECTID), np. punkt {point} o "
        "{hour}",
    ),
    "hour_unresolved": Text(
        "{count} points of PIG-PIB's automatic measurements left the hours 01:00 and "
        "02:00 of {days} out: no page of the stored hour 02 tells them apart",
        "{count} punktów automatycznych pomiarów PIG-PIB pominęło godziny 01:00 i "
        "02:00 dnia {days}: żadna strona zapisanej godziny 02 ich nie rozróżnia",
    ),
    "hour_future": Text(
        "{count} rows of PIG-PIB's automatic measurements lie after the answers that "
        "gave them; they stay in the captures and out of the series",
        "{count} wierszy automatycznych pomiarów PIG-PIB leży po czasie odpowiedzi, "
        "które je przyniosły; zostają w zapisach, poza serią",
    ),
    "point_without_id": Text(
        "{count} rows of PIG-PIB's automatic measurements in {month} name no point "
        "(PSH_MONITORING_ID empty or below 1) under {places} location names (e.g. "
        "{names}): they stay in the captures and out of the series",
        "{count} wierszy automatycznych pomiarów PIG-PIB w {month} nie wskazuje "
        "punktu (PSH_MONITORING_ID pusty lub mniejszy od 1) pod {places} nazwami "
        "miejsc (np. {names}): zostają w zapisach, poza serią",
    ),
    "station_unknown": Text(
        "{count} points of PIG-PIB's readings are missing from its points (e.g. "
        "{codes}): kept in the series without a ground elevation, so without H_asl",
        "{count} punktów pomiarów PIG-PIB nie ma wśród jego punktów (np. {codes}): "
        "zostają w serii bez rzędnej terenu, więc bez H_asl",
    ),
    "station_identity_changed": Text(
        "{count} points of PIG-PIB changed their CBDH number or their place since the "
        "previous points (e.g. {codes}): the ID may name another point",
        "{count} punktów PIG-PIB zmieniło numer CBDH albo położenie od poprzednich "
        "punktów (np. {codes}): ID może oznaczać inny punkt",
    ),
    # The logger table (mwp_auto table 1) and its hourly water temperature (ADR-041).
    "logger_rows_removed": Text(
        "PIG-PIB's logger table counts {count} rows now, fewer than the {captured} "
        "rows the raw root holds of its stored days from {first} on: rows were removed",
        "Tabela rejestratorów PIG-PIB liczy teraz {count} wierszy, mniej niż "
        "{captured} wierszy jej zapisanych dób od {first}, które ma repozytorium "
        "surowe: wiersze usunięto",
    ),
    "logger_hour_revised": Text(
        "{count} hours of PIG-PIB's logger temperature had rows with different values "
        "in {month} (the later OBJECTID kept), e.g. point {point} at {hour}",
        "{count} godzin temperatury z rejestratorów PIG-PIB miało w {month} wiersze o "
        "różnych wartościach (zachowano późniejszy OBJECTID), np. punkt {point} o "
        "{hour}",
    ),
    "logger_hour_unresolved": Text(
        "{count} points of PIG-PIB's logger temperature left the hours 01:00 and "
        "02:00 of {days} out: no page of the stored hour 02 tells them apart",
        "{count} punktów temperatury z rejestratorów PIG-PIB pominęło godziny 01:00 i "
        "02:00 dnia {days}: żadna strona zapisanej godziny 02 ich nie rozróżnia",
    ),
    "logger_hour_future": Text(
        "{count} temperature rows of PIG-PIB's logger table lie after the answers that "
        "gave them; they stay in the captures and out of the series",
        "{count} wierszy temperatury z tabeli rejestratorów PIG-PIB leży po czasie "
        "odpowiedzi, które je przyniosły; zostają w zapisach, poza serią",
    ),
    "logger_point_without_id": Text(
        "{count} temperature rows of PIG-PIB's logger table in {month} name no point "
        "(mwp_otwor_id empty or below 1) under {places} point names (e.g. {names}): "
        "they stay in the captures and out of the series",
        "{count} wierszy temperatury z tabeli rejestratorów PIG-PIB w {month} nie "
        "wskazuje punktu (mwp_otwor_id pusty lub mniejszy od 1) pod {places} nazwami "
        "punktów (np. {names}): zostają w zapisach, poza serią",
    ),
    "logger_station_unknown": Text(
        "{count} points of PIG-PIB's logger table are missing from its points (e.g. "
        "{codes}): their temperature stays in the series",
        "{count} punktów tabeli rejestratorów PIG-PIB nie ma wśród jego punktów (np. "
        "{codes}): ich temperatura zostaje w serii",
    ),
    "quantity_unknown": Text(
        "{count} rows of PIG-PIB's logger table in {month} hold a quantity or unit "
        "the parser does not know ({quantities}): they stay in the captures and out "
        "of the series",
        "{count} wierszy tabeli rejestratorów PIG-PIB w {month} ma wielkość lub "
        "jednostkę nieznaną parserowi ({quantities}): zostają w zapisach, poza serią",
    ),
    "value_sentinel": Text(
        "{count} temperature rows of PIG-PIB's logger table in {month} hold the "
        "placeholder value 999999999 (e.g. points {codes}): they stay in the captures "
        "and out of the series",
        "{count} wierszy temperatury z tabeli rejestratorów PIG-PIB w {month} ma "
        "wartość zastępczą 999999999 (np. punkty {codes}): zostają w zapisach, poza "
        "serią",
    ),
    "date_mismatch": Text(
        "{count} temperature rows of PIG-PIB's logger table in {month} carry a stored "
        "date (rok, miesiac, dzien) other than the date of their stored time (e.g. "
        "point {point} at {hour}): they stay in the captures and out of the series",
        "{count} wierszy temperatury z tabeli rejestratorów PIG-PIB w {month} ma "
        "zapisaną datę (rok, miesiac, dzien) inną niż data zapisanego czasu (np. punkt "
        "{point} o {hour}): zostają w zapisach, poza serią",
    ),
}
