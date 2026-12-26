<!-- BEGIN obserwator -->
## Obserwator

Obserwator podaje publiczne dane hydrologiczne, meteorologiczne, hydrogeologiczne i oceanograficzne: wodowskazy, stacje pogodowe, otwory, źródła i mareografy, ich archiwa, wartości bieżące, szeregi i analizy, opady PMAXTP. Nie służy do terenu i rastrów (użyj Kartografa) ani do liczenia statystyk (robią to Hydrolog, Statystyk i Meteorolog na jego szeregach).

Zasada: znajdź, sprawdź, uruchom, odczytaj.

1. Znajdź: `obserwator commands list`, potem `obserwator commands schema --command NAZWA`; nie zgaduj opcji, kluczy zbiorów ani kodów stacji.
2. Sprawdź: dodaj `--check` do komendy, która zapisuje (`store sync`, `series build`, eksport); poda plan i niczego nie zapisze.
3. Uruchom z `--json`: wynik to koperta `obserwator-result/1`, błąd to dokument `obserwator-error/1` w ostatniej linii stderr (decyduj według `code` i `details.reason`).
4. Odczytaj `result` i `notices`; `attribution` i `terms_notice` przekazuj razem z danymi.

```bash
obserwator stations find --kind hydro --query warszawa --json
obserwator store sync --datasets pl.imgw.hydro_daily --years 2024 --check --json
obserwator store sync --datasets pl.imgw.hydro_daily --years 2024 --json
obserwator series build --dataset pl.imgw.hydro_daily --json
obserwator series read --dataset pl.imgw.hydro_daily --station 149190310 --json
obserwator series export --dataset pl.imgw.hydro_daily --station 149190310 --output q.csv --json
obserwator pmaxtp fetch --latitude 52.23 --longitude 21.01 --json
```

Aktualizacja tego bloku: `obserwator commands guide --format agents-md-block --lang pl --inject AGENTS.md`.
Pełny przewodnik: https://raw.githubusercontent.com/Daldek/Obserwator/main/AGENTS.md
<!-- END obserwator -->
