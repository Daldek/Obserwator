"""Messages of ``agent_guide.py``: the words of AGENTS.md and llms.txt."""

from obserwator.messages import Text

MESSAGES = {
    "country_poland": Text(
        "Poland",
        "Polska",
    ),
    "country_czechia": Text(
        "Czechia",
        "Czechy",
    ),
    "country_sweden": Text(
        "Sweden",
        "Szwecja",
    ),
    "country_finland": Text(
        "Finland",
        "Finlandia",
    ),
    "country_denmark": Text(
        "Denmark",
        "Dania",
    ),
    "country_slovakia": Text(
        "Slovakia",
        "Słowacja",
    ),
    "country_netherlands": Text(
        "Netherlands",
        "Niderlandy",
    ),
    "country_france": Text(
        "France",
        "Francja",
    ),
    "country_luxembourg": Text(
        "Luxembourg",
        "Luksemburg",
    ),
    "country_none": Text(
        "no single country",
        "bez jednego kraju",
    ),
    "effect_read": Text(
        "Read — no network, no writes",
        "Odczyt — bez sieci i zapisu",
    ),
    "effect_network": Text(
        "Network — connects to a source, writes nothing",
        "Sieć — łączy się ze źródłem, nic nie zapisuje",
    ),
    "effect_add": Text(
        "Write — new files, versions or tasks; `--check` first",
        "Zapis — nowe pliki, wersje albo zadania; najpierw `--check`",
    ),
    "effect_replace": Text(
        "Overwrite — may replace an existing file or manifest; `--check` first",
        "Nadpisanie — może zastąpić istniejący plik albo manifest; najpierw `--check`",
    ),
    "mark_itself": Text(
        "is a check",
        "jest sprawdzeniem",
    ),
    "mark_local": Text(
        "local",
        "lokalna",
    ),
    "station_sources": Text(
        "Station sources (`*_stations`, `*_now`, `*.station_list`, "
        "`pl.imgw.*_details`, `*.platforms`, `*.sites`): `store sync` alone.",
        "Źródła stacji (`*_stations`, `*_now`, `*.station_list`, "
        "`pl.imgw.*_details`, `*.platforms`, `*.sites`): `store sync` osobno.",
    ),
    # Braces of a key pattern are doubled: the text is a format string.
    "captures": Text(
        "Captures (`pl.*_{{current,operational,logger}}`, "
        "`cz.chmu.{{hydro_current,hydro_recent,meteo_current}}`, unverified, one version a UTC day): "
        "`store sync` alone (`start`/`end`: closed UTC days).",
        "Zapisy (`pl.*_{{current,operational,logger}}`, "
        "`cz.chmu.{{hydro_current,hydro_recent,meteo_current}}`, niezweryfikowane, wersja na dobę UTC): "
        "`store sync` osobno (`start`/`end`: zakończone doby UTC).",
    ),
    "outside_store": Text(
        "Download only (`datasets download`):",
        "Do pobrania (`datasets download`):",
    ),
    "header_status": Text(
        "Status",
        "Status",
    ),
    "header_exit_code": Text(
        "CLI exit code",
        "Kod wyjścia CLI",
    ),
    "header_meaning": Text(
        "Meaning",
        "Znaczenie",
    ),
    "status_ok": Text(
        "no failures",
        "bez porażek",
    ),
    "status_partial": Text(
        "some items failed — read `items[].status`, `error_code`; the others are done",
        "część pozycji nieudana — czytaj `items[].status`, `error_code`; reszta jest "
        "gotowa",
    ),
    "status_failed": Text(
        "no item succeeded (in a plan: `check_failed`); the envelope is complete",
        "żadna pozycja się nie udała (w planie: `check_failed`); koperta jest pełna",
    ),
    "status_cancelled": Text(
        "cancelled (Ctrl+C, a cancelled request); a partial `result` or `null`",
        "przerwano (Ctrl+C, anulowanie żądania); `result` częściowy albo `null`",
    ),
    "rule_learn_commands": Text(
        "**Learn the commands:** `obserwator commands list --json`, then `obserwator "
        "commands schema --command … --json`: options in `options`, other rules in "
        "`rules`, effects in `effects` (`writes`, `network`, `idempotent`).",
        "**Poznaj komendy:** `obserwator commands list --json`, potem `obserwator "
        "commands schema --command … --json`: opcje w `options`, inne reguły w "
        "`rules`, skutki w `effects` (`writes`, `network`, `idempotent`).",
    ),
    "rule_check_first": Text(
        "**Check without writing:** `--check` (CLI), `?check=true` (REST, POST), "
        "`check: true` (MCP; the default of writing commands), `check_command()` "
        "(Python) → an `obserwator-plan/1` plan, nothing written or downloaded. "
        "`store check` is a check itself. Ask the user about a large plan.",
        "**Sprawdź bez zapisu:** `--check` (CLI), `?check=true` (REST, POST), "
        "`check: true` (MCP; domyślne dla komend zapisujących), `check_command()` "
        "(Python) → plan `obserwator-plan/1` bez zapisu i pobierania. `store "
        "check` sam jest sprawdzeniem. Przy dużym planie zapytaj użytkownika.",
    ),
    "rule_run": Text(
        "**Run:** without `check`; read the `status` of the envelope, not only the "
        "exit code.",
        "**Uruchom:** bez `check`; czytaj `status` koperty, nie tylko kod wyjścia.",
    ),
    "rule_read_offline": Text(
        "**Read offline:** `store info`, `store scan`, `series summary`, `series "
        "read` (`limit`/`cursor`), `pmaxtp read`.",
        "**Czytaj offline:** `store info`, `store scan`, `series summary`, `series "
        "read` (`limit`/`cursor`), `pmaxtp read`.",
    ),
    "rule_decide_by_codes": Text(
        "**Decide by codes:** `code`, `status`, `items[].status`, `error_code`; "
        "`message` is for humans, `hint` names the option or command that fixes the "
        "error.",
        "**Decyduj po kodach:** `code`, `status`, `items[].status`, `error_code`; "
        "`message` jest dla człowieka, `hint` wskazuje opcję albo komendę naprawiającą "
        "błąd.",
    ),
    "symbol_station_code": Text(
        "STATION_CODE",
        "KOD_STACJI",
    ),
    "symbol_wigos_id": Text(
        "WIGOS_ID",
        "KOD_WIGOS",
    ),
    "flow_precipitation_title": Text(
        "Daily precipitation at the Poznań station, 2010–2020",
        "Opady dobowe ze stacji Poznań, 2010–2020",
    ),
    "flow_precipitation_find_station": Text(
        "several hits → ask the user; the code of the chosen station is "
        "`STATION_CODE`.",
        "kilka trafień → zapytaj użytkownika; kod wybranej stacji to `KOD_STACJI`.",
    ),
    "flow_precipitation_choose_dataset": Text(
        "Start with `pl.imgw.meteo_precip_daily` (precipitation stations, `P`): the "
        "station list does not tell a station's network.",
        "Zacznij od `pl.imgw.meteo_precip_daily` (stacje opadowe, `P`): lista stacji "
        "nie mówi, w której sieci jest stacja.",
    ),
    "flow_precipitation_plan": Text(
        "plan: files and bytes; the archives cover the whole country, so tell the "
        "user the size.",
        "plan: pliki i bajty; archiwa obejmują cały kraj, więc podaj użytkownikowi "
        "rozmiar.",
    ),
    "flow_after_consent": Text(
        "after the user agrees.",
        "po zgodzie użytkownika.",
    ),
    "flow_series_build": Text(
        "the station series in the data root.",
        "szeregi stacji w katalogu danych.",
    ),
    "flow_precipitation_summary": Text(
        "the station is missing → repeat steps 3–6 with "
        "`pl.imgw.meteo_{{climate,synop}}_daily` in turn; missing from all → tell "
        "the user, do not substitute another station.",
        "brak stacji → powtórz kroki 3–6 z `pl.imgw.meteo_{{climate,synop}}_daily` "
        "po kolei; brak we wszystkich → powiedz użytkownikowi, nie podstawiaj innej "
        "stacji.",
    ),
    "flow_czech_discharge_title": Text(
        "Daily discharge of a Czech station (ČHMÚ)",
        "Przepływy dobowe stacji czeskiej (ČHMÚ)",
    ),
    "flow_czech_discharge_find_station": Text(
        "the WIGOS identifier of the chosen station is `WIGOS_ID`.",
        "identyfikator WIGOS wybranej stacji to `KOD_WIGOS`.",
    ),
    "flow_czech_discharge_plan": Text(
        "plan: the station files by year.",
        "plan: pliki stacji po latach.",
    ),
    "flow_czech_discharge_continue": Text(
        "Then steps 4, 5 and 7 of flow 1 with `cz.chmu.hydro_daily`, `--stations` or "
        "`--station` `WIGOS_ID` and `--variables Q`.",
        "Dalej kroki 4, 5 i 7 przepływu 1 z `cz.chmu.hydro_daily`, `--stations` albo "
        "`--station` `KOD_WIGOS` i `--variables Q`.",
    ),
    "flow_next_pages": Text(
        "next pages: `--cursor` = `page.next_cursor`.",
        "kolejne strony: `--cursor` = `page.next_cursor`.",
    ),
    "summary": Text(
        "Version {version}. Providers: {providers}. Datasets in the registry: "
        "{datasets}. Commands of the catalog shared by every interface: {commands} "
        "(groups: {groups}).",
        "Wersja {version}. Dostawcy: {providers}. Zbiory w rejestrze: {datasets}. "
        "Komendy katalogu wspólnego dla wszystkich interfejsów: {commands} (grupy: "
        "{groups}).",
    ),
    "providers": Text(
        "Providers: `datasets providers --json` gives each one's `id`, `country`, "
        "`key_prefix`, `station_code_pattern`, `license` and API key variable "
        "(`credential`); `datasets list --provider <id> --json` its datasets. Served by "
        "default (servers; `stations find` without `provider`): {served}; the others "
        "only when an instance turns them on or `provider` names them. Final "
        "attribution lines: {final}; the others' are drafts, which no server serves.",
        "Dostawcy: `datasets providers --json` podaje dla każdego `id`, `country`, "
        "`key_prefix`, `station_code_pattern`, `license` i zmienną klucza API "
        "(`credential`); `datasets list --provider <id> --json` jego zbiory. Domyślnie "
        "serwowani (serwery; `stations find` bez `provider`): {served}; pozostali tylko "
        "gdy włączy ich instancja albo wskaże ich `provider`. Ostateczne linie "
        "atrybucji: {final}; u pozostałych to szkice, których żaden serwer nie serwuje.",
    ),
    "flags_lists": Text(
        "- Lists ({lists}): comma-separated values (`--months 1,2`) or a repeated "
        "flag (`-s A -s B`). Years ({years}): `2024`, `2020-2023` or "
        "`2018,2020-2023`. Dates ({dates}): ISO `YYYY-MM-DD`.",
        "- Listy ({lists}): wartości po przecinku (`--months 1,2`) albo powtórzona "
        "flaga (`-s A -s B`). Roczniki ({years}): `2024`, `2020-2023` "
        "albo `2018,2020-2023`. Daty ({dates}): ISO `RRRR-MM-DD`.",
    ),
    "flags_switches": Text(
        "- On by default: {toggles} (`--no-…` turns it off); the other boolean flags "
        "({switches}) take no value and turn their option on.",
        "- Domyślnie włączone: {toggles} (`--no-…` wyłącza); inne flagi logiczne "
        "({switches}) są bez wartości i włączają swoją opcję.",
    ),
    "flags_environment": Text(
        "- Environment: `OBSERWATOR_ROOT` — the data root, the default `--root`, else "
        "`<data_dir>/obserwator`; `OBSERWATOR_RAW_ROOT` — the raw root, the default "
        "`--raw-root` and `--root` of {raw}, else `<data_dir>/obserwator-raw` (CLI, "
        "MCP stdio; {roots}); `OBSERWATOR_LANG` — the language of the CLI help and "
        "progress lines, the default `--lang` (`pl`, `en`).",
        "- Środowisko: `OBSERWATOR_ROOT` — katalog danych, domyślne `--root`, inaczej "
        "`<data_dir>/obserwator`; `OBSERWATOR_RAW_ROOT` — katalog surowy, domyślne "
        "`--raw-root` i `--root` {raw}, inaczej `<data_dir>/obserwator-raw` "
        "(CLI, MCP stdio; {roots}); `OBSERWATOR_LANG` — język pomocy CLI, linii "
        "postępu i domyślny `--lang` (`pl`, `en`).",
    ),
    "flags_root_when": Text(
        "{command} — only with {conditions}",
        "{command} — tylko przy {conditions}",
    ),
}
