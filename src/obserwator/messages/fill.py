"""Messages of ``store/fill.py`` and ``cli/fill_cmd.py`` (ADR-080)."""

from obserwator.messages import Text

MESSAGES = {
    "provider_off": Text(
        "{provider} is not served ([obserwator.instance.providers]): nothing of it is "
        "fetched",
        "{provider} nie jest udostępniany ([obserwator.instance.providers]): nic z niego "
        "nie jest pobierane",
    ),
    "private": Text(
        "{dataset} is not fetched: it is not public in [obserwator.capture]. Set it to "
        "public to fetch and show it, or to off to show the series without it",
        "{dataset} nie jest pobierany: nie jest publiczny w [obserwator.capture]. Ustaw "
        "public, by go pobierać i pokazywać, albo off, by pokazywać szeregi bez niego",
    ),
    "private_pages": Text(
        "{dataset} is not fetched: it is of the same service as {source}, which is not "
        "public in [obserwator.capture]",
        "{dataset} nie jest pobierany: pochodzi z tego samego serwisu co {source}, "
        "który nie jest publiczny w [obserwator.capture]",
    ),
    "off": Text(
        "{dataset} is not fetched: {source} is off in [obserwator.capture]",
        "{dataset} nie jest pobierany: {source} jest wyłączony (off) w "
        "[obserwator.capture]",
    ),
    "restricted": Text(
        "{dataset} is not built: it is under the E-OBS data policy "
        '(e_obs = "on" of [obserwator.instance])',
        "{dataset} nie jest budowany: podlega polityce danych E-OBS "
        '(e_obs = "on" w [obserwator.instance])',
    ),
    "step": Text("[{number}/{count}] {call}", "[{number}/{count}] {call}"),
    "plan_heading": Text(
        "{count} steps, from {raw_root} into {root}; what is stored already is not "
        "fetched again:",
        "Kroki: {count}, z {raw_root} do {root}; tego, co już zapisane, nie pobiera się "
        "drugi raz:",
    ),
    "estimates_heading": Text(
        "The whole record of a provider the first time, roughly (one file at a time, one "
        "core of a computer of 2015):",
        "Cały zasób dostawcy za pierwszym razem, w przybliżeniu (po jednym pliku, jeden "
        "rdzeń komputera z 2015 roku):",
    ),
    "estimate": Text(
        "  {provider}: {size}, {time}",
        "  {provider}: {size}, {time}",
    ),
    "size": Text("{size} GB to download", "{size} GB do pobrania"),
    "size_unknown": Text("size not measured", "rozmiaru nie zmierzono"),
    "hours": Text("up to {hours} h", "do {hours} godz."),
    "hours_unknown": Text("time not measured", "czasu nie zmierzono"),
    "left_heading": Text("Left out by the settings:", "Pominięte przez ustawienia:"),
    "done": Text(
        "{ok} steps went well, {partial} in part, {failed} failed, {rest} were done "
        "before or did not run",
        "Udane kroki: {ok}, częściowe: {partial}, nieudane: {failed}, zrobione wcześniej "
        "albo nieuruchomione: {rest}",
    ),
    "again": Text(
        "Run the same command again: it goes on from there",
        "Uruchom to samo polecenie jeszcze raz: ruszy dalej od tego miejsca",
    ),
    "again_whole": Text(
        "What the steps above lack is told where each of them ran. The same command run "
        "again asks for it and leaves what is there",
        "Czego brakuje w krokach powyżej, jest napisane tam, gdzie każdy z nich działał. "
        "To samo polecenie uruchomione jeszcze raz o to zapyta i zostawi to, co już jest",
    ),
    "bad_first_year": Text(
        "--first-year must be a year from 1800 to {last}",
        "--first-year musi być rokiem od 1800 do {last}",
    ),
    "help": Text(
        "Fetch and build everything the settings allow, one step after another",
        "Pobierz i zbuduj wszystko, na co pozwalają ustawienia, krok po kroku",
    ),
    "help_first_year": Text(
        "The first year of the measurements; without it every dataset from its first",
        "Pierwszy rok pomiarów; bez tej opcji każdy zbiór od swojego pierwszego roku",
    ),
    "help_check": Text(
        "Show the steps, what the settings leave out and a rough size and time; fetch "
        "nothing",
        "Pokaż kroki, to, co pomijają ustawienia, oraz przybliżony rozmiar i czas; "
        "niczego nie pobieraj",
    ),
    "help_raw_root": Text(
        "The raw root the files are stored in; without it the default one",
        "Katalog surowy, w którym są zapisywane pliki; bez tej opcji domyślny",
    ),
    "help_root": Text(
        "The data root the series are built in; without it the default one",
        "Katalog danych, w którym powstają szeregi; bez tej opcji domyślny",
    ),
}
