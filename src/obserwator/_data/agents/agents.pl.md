# Obserwator — przewodnik dla agentów (wersja <!-- obserwator:version -->)

> Plik generowany z katalogu komend: `obserwator commands guide --format agents --lang pl`. Nie edytuj ręcznie.

## Czym jest Obserwator

Obserwator to biblioteka Pythona, CLI `obserwator`, REST API i serwer MCP do publicznych danych hydrologicznych i meteorologicznych. Archiwa trafiają do wersjonowanego katalogu surowego (niezmienne wersje SHA-256) albo zwykłych plików; szeregi, katalogi i analizy z nich trafiają do katalogu danych, czytane offline.

Archiwalne i bieżące dane stacji dostawców, lokalne kopie i opady maksymalne PMAXTP. Nieobsługiwane: prognozy, klimatyczne `now` i `recent` ČHMÚ, PMAXTP poza Polską. Instalacja z tagu Git wydania, nie z PyPI: `uv tool install "obserwator[cli] @ git+https://github.com/Daldek/Obserwator.git@v<wersja>"` (wersja z nagłówka; `[mcp]`: serwer MCP, `[store]`: szeregi Parquet).

<!-- obserwator:providers -->

## Zasady: sprawdź → uruchom → przeczytaj

<!-- obserwator:rules -->

## Interfejsy

|Interfejs|Wywołanie|Wynik|Błąd|
|---|---|---|---|
|Python|`run_command("<grupa> <komenda>", options={...})`|`CommandResult` (`to_json()`)|`ObserwatorError` (`code`, `detail`, `hint`, `details`); `obserwator.error_report.error_report(exc).to_dict()` = dokument błędu|
|CLI|`obserwator <grupa> <komenda> --opcja wartość --json` (flaga: `--` + nazwa opcji, `-` zamiast `_`)|`--json`: koperta JSON w linii stdout (bez niego podsumowanie)|ostatnia linia stderr: dokument błędu `obserwator-error/1`; kod wyjścia|
|REST|`/api/v1/<grupa>/<komenda>` (GET: parametry zapytania, POST: ciało JSON)|200 + koperta, także dla `partial` i `failed`|`application/problem+json` (z `hint`)|
|MCP|narzędzie `obserwator_<grupa>_<komenda>`|`structuredContent` = koperta|`isError: true` + dokument błędu `obserwator-error/1`|

- **REST:** katalogi ustawia serwer (`OBSERWATOR_ROOT`, `OBSERWATOR_RAW_ROOT`); bez opcji lokalnych; zapis (POST bez `?check=true`) wymaga zgody serwera i `X-API-Key`.
- **MCP:** `obserwator mcp` (stdio): zapisy tylko planują (`check` = `true`) do `--allow-writes`. `/mcp` serwera REST (`OBSERWATOR_MCP_ENABLED=true`) tylko czyta i planuje.
- **Język:** wynik maszynowy po angielsku, polski: `--lang pl` (`commands list|schema|guide`, inaczej podsumowanie CLI bez `--json`), `lang: "pl"` (MCP), `Accept-Language: pl` (REST).

## Koperta, statusy i błędy

Komenda zwraca kopertę `obserwator-result/1` `{schema, tool, version, command, check, status, result, attribution, terms_notice, notices}`: `result` to dokument z własnym `schema`, ich lista albo null; `attribution` i `terms_notice` są przy danych dostawców; `notices` to `{level, code, message}`. W komendach listowych `result` to lista, z `page` `{total, next_cursor, truncated}`: dopóki `truncated`, podaj `next_cursor` jako `cursor`. Strumień bez `output` to same linie danych: stdout CLI albo załącznik REST (nagłówki `X-Obserwator-Status`, `X-Obserwator-Notices`).

<!-- obserwator:statuses -->

Błąd ma kod z zamkniętego rejestru, wspólny dla interfejsów; `details.option` wskazuje błędną opcję. Kody (wyjście CLI/status HTTP; `—`: nigdy): <!-- obserwator:errors -->.

## Zbiory danych

Klucz zbioru: `<kraj>.<dostawca>.<zbiór>`; slug (`imgw_hydro_daily`) i alias (`hydro/dobowe`) tylko na wejściu. Zbiory magazynu według dostawców (zmienne, jednostki i pierwsze lata: `datasets list`):

<!-- obserwator:datasets -->

- `stations`: WIGOS (wymagane dla `cz.chmu.*` w `datasets files|download` i dla `cz.chmu.meteo_daily`; poza tym opcjonalne w `store check|sync`, brak = każda stacja z listingu), 9 cyfr (`pl.imgw.meteo_synop_*`), `GDANSKIEWODY-<nr>`, `CMEMS-<platforma>` albo `SMHI-M<id>`/`SMHI-H<id>` (metobs/hydroobs), cztery ostatnie opcjonalne w `store check|sync`; jeden rodzaj plików naraz. `years`: wymagane w `datasets files|download` i, dla `pl.{imgw,gdanskiewody}.*` oraz `xx.cmems.{monthly,latest}`, w `store check|sync`; tam opcjonalne dla `cz.chmu.*` (brak = opublikowane); nigdy dla `cz.chmu.{meteo_daily,groundwater_characteristic}`, `xx.cmems.history`, `se.smhi.*`; nie przed `first_year` z `datasets list`. `months` tylko dla `pl.*` i `xx.cmems.{monthly,latest}`, `params` tylko dla `pl.imgw.hydro_semiannual`, `release` tylko dla `pl.camels.release` (domyślnie najnowsze), bez innych selektorów.

## Komendy

Znaczniki: `[output, …]` opcje zapisujące plik; `[jest sprawdzeniem]` sama planuje; `[lokalna]` bez trasy REST.

<!-- obserwator:commands -->

## Flagi i wartości

<!-- obserwator:flags -->

## Typowe przepływy

<!-- obserwator:flows -->

## Czego nie robić

1. Nie składaj ani nie przeszukuj URL-i dostawców — `datasets files|download`, `store sync`.
2. Nie uruchamiaj zapisu (`store sync`, `series build`, `datasets download`) bez planu i zgody użytkownika.
3. Nie zgaduj stacji ani zbioru: przy kilku trafieniach `stations find` zapytaj; stację w zbiorze sprawdź `series summary`.
4. Nie edytuj, nie przenoś ani nie usuwaj plików magazynu — tylko rośnie.
5. Nie pobieraj „na zapas”: zawężaj `years`, `months` i `stations`.
6. Długie listy czytaj stronami (`limit`, `cursor`); używaj `series read` albo `series export --output`, nie CSV.
7. Nie odpytuj `current …` w pętli (API na żywo); zachowaj wynik.
8. Pokazuj linie `attribution` i `terms_notice` (i `license_terms`) dosłownie z danymi i w tym, co z nich zrobisz.
9. `version` wskazuj tylko pod `*/versions/` katalogu, bez `..`; w REST i MCP/HTTP względnie do katalogu.

Rozwijasz to repozytorium? Przeczytaj CLAUDE.md.
