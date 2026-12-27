"""Messages of ``store/prune.py`` and ``cli/prune_cmd.py``."""

from obserwator.messages import Text

MESSAGES = {
    "needs_slot": Text(
        "Name the slot to delete superseded versions of",
        "Podaj slot, z którego usunąć zastąpione wersje",
    ),
    "hint_slot": Text(
        "obserwator store versions --json gives each slot",
        "Sloty wypisuje obserwator store versions --json",
    ),
    "needs_pins": Text(
        "Give the list of the versions projects pin with --keep, or say with --no-pins "
        "that no project pins any",
        "Podaj listę wersji przypiętych przez projekty w --keep albo --no-pins, gdy "
        "żaden projekt nic nie przypina",
    ),
    "hint_list": Text(
        "archiwista version list-pinned --json > pinned.json makes the list",
        "Listę tworzy archiwista version list-pinned --json > pinned.json",
    ),
    "needs_yes": Text("Deleting versions needs --yes", "Usunięcie wersji wymaga --yes"),
    "hint_check": Text(
        "Run it with --check first: it shows what would go and what stays",
        "Uruchom najpierw z --check: pokaże, co zniknie i co zostanie",
    ),
    "not_a_list_of_pins": Text(
        "{path} is not a list of pinned versions: {exc}",
        "{path} nie jest listą przypiętych wersji: {exc}",
    ),
    "list_of_no_project": Text(
        "The list was made of no project, so it cannot tell what is pinned: {path}",
        "Listę zrobiono bez żadnego projektu, więc nie mówi, co jest przypięte: {path}",
    ),
    "hint_no_project": Text(
        "Make it as the user whose Archiwista knows the project directories; if there "
        "are no projects, say so with --no-pins",
        "Utwórz ją jako użytkownik, którego Archiwista zna katalogi projektów; jeśli "
        "projektów nie ma, podaj --no-pins",
    ),
    "list_is_old": Text(
        "The list of pinned versions is older than a day: {listed_at}",
        "Lista przypiętych wersji ma ponad dzień: {listed_at}",
    ),
    "hint_list_is_old": Text(
        "Make it again: archiwista version list-pinned --json > pinned.json; "
        "--allow-old-list takes it as it is",
        "Utwórz ją od nowa: archiwista version list-pinned --json > pinned.json; "
        "--allow-old-list przyjmie ją taką, jaka jest",
    ),
    "unknown_slot": Text("An unknown slot: {slot}", "Nieznany slot: {slot}"),
    "slots_of_one_root": Text(
        "Name slots of the raw root or of the data root, not of both",
        "Podaj sloty z katalogu surowego albo z katalogu danych, nie z obu",
    ),
    "root_is_read": Text(
        "A build reads the versions of this root",
        "Budowa czyta właśnie wersje z tego katalogu głównego",
    ),
    "hint_root_is_read": Text("Wait until it ends", "Poczekaj, aż się skończy"),
    "root_is_written": Text(
        "A build or a download writes this root, or broke off within the last 24 "
        "hours: .incoming/{name}",
        "Do tego katalogu głównego pisze właśnie budowa lub pobieranie albo przerwano je w "
        "ciągu ostatnich 24 godzin: .incoming/{name}",
    ),
    "hint_root_is_written": Text(
        "Wait until it ends; what an interrupted one left counts for 24 hours",
        "Poczekaj na koniec; to, co zostało po przerwanym, liczy się przez 24 godziny",
    ),
    "versions_stay": Text(
        "Nothing was deleted, because these versions have to stay: {versions}",
        "Nic nie usunięto, bo te wersje muszą zostać: {versions}",
    ),
    "hint_versions_stay": Text(
        "--check shows which project, analysis or observation needs each",
        "--check pokazuje, który projekt, analiza lub obserwacja ich potrzebuje",
    ),
    "not_a_version_of_the_slots": Text(
        "No version of the named slots: {version}",
        "Podane sloty nie mają takiej wersji: {version}",
    ),
    "hint_versions": Text(
        "Give the directory relative to the root, as --check without --version-path "
        "shows it",
        "Podaj katalog względem katalogu głównego, tak jak pokazuje go --check bez --version-path",
    ),
    "unknown_sources": Text(
        "Nothing was deleted, because it cannot be told which versions this one "
        "needs: {version}",
        "Nic nie usunięto, bo nie wiadomo, jakich wersji potrzebuje: {version}",
    ),
    "link_in_the_path": Text(
        "A symbolic link in the way of a deletion: {name}",
        "Dowiązanie symboliczne na drodze usuwania: {name}",
    ),
    "not_atomic": Text(
        "The version cannot be taken out in one step, since its directory lies on "
        "another file system than the root: {version}",
        "Wersji nie da się wyjąć jednym krokiem, bo jej katalog leży na innym systemie "
        "plików niż katalog główny: {version}",
    ),
    "cancelled": Text(
        "Stopped after {count} deleted versions; the others are whole",
        "Zatrzymano po usunięciu {count} wersji; pozostałe są całe",
    ),
}
