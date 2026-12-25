"""Messages of the catchments read from Kartograf's store (``store/catchments.py``, ADR-037)."""

from obserwator.messages import Text

MESSAGES = {
    "needs_extra": Text(
        "The catchments need the extra catchments (Kartograf 0.9.0 or newer, shapely, "
        "pyproj, pyogrio); missing: {module}",
        "Zlewnie wymagają dodatku catchments (Kartograf 0.9.0 lub nowszy, shapely, "
        "pyproj, pyogrio); brakuje: {module}",
    ),
    "hint_extra": Text(
        "Install Obserwator with the extra catchments: {install}",
        "Zainstaluj Obserwatora z dodatkiem catchments: {install}",
    ),
    "hint_download": Text(
        "Fetch the catchments of {source} into Kartograf's store first: kartograf "
        "hydro download --product camels --country {country} --whole-country (give the "
        "store with --kartograf-root, else Kartograf's default store is read)",
        "Najpierw pobierz zlewnie {source} do magazynu Kartografa: kartograf hydro "
        "download --product camels --country {country} --whole-country (magazyn wskaż "
        "przez --kartograf-root, inaczej czytany jest domyślny magazyn Kartografa)",
    ),
    "hint_build": Text(
        "Build them from Kartograf's store: obserwator catchments build --provider "
        "{provider}",
        "Zbuduj je z magazynu Kartografa: obserwator catchments build --provider "
        "{provider}",
    ),
    "no_collection": Text(
        "No collection gives the catchments of the gauges of {provider}: name one of "
        "{allowed}",
        "Żaden zbiór nie podaje zlewni wodowskazów dostawcy {provider}: podaj jednego z "
        "{allowed}",
    ),
    "other_provider": Text(
        "The catchments version {version} is of the gauges of {provider}",
        "Wersja zlewni {version} dotyczy wodowskazów dostawcy {provider}",
    ),
    "no_kartograf_store": Text(
        "No Kartograf store at {root}",
        "Brak magazynu Kartografa w {root}",
    ),
    "not_kartograf_store": Text(
        "{root} is no Kartograf store: it has no {marker}",
        "{root} nie jest magazynem Kartografa: nie ma pliku {marker}",
    ),
    "no_kartograf_file": Text(
        "The Kartograf store {root} has no {unit} of {segment}: no {source} release "
        "was fetched into it",
        "Magazyn Kartografa {root} nie ma pliku {unit} segmentu {segment}: nie "
        "pobrano do niego żadnego wydania {source}",
    ),
    "kartograf_sidecar_unreadable": Text(
        "The sidecar of {path} in Kartograf's store cannot be read",
        "Nie można odczytać pliku metadanych {path} w magazynie Kartografa",
    ),
    "kartograf_file_unexpected": Text(
        "{path} is no file of {dataset} in {crs} with its release in the sidecar",
        "{path} nie jest plikiem {dataset} w {crs} z wydaniem w pliku metadanych",
    ),
    "kartograf_without_lines": Text(
        "The sidecar of {path} carries no attribution lines",
        "Plik metadanych {path} nie zawiera linii atrybucji",
    ),
    "kartograf_file_changed": Text(
        "{path} differs from the SHA-256 of its sidecar: the file in Kartograf's store "
        "changed after it was written",
        "{path} różni się od SHA-256 z pliku metadanych: plik w magazynie Kartografa "
        "zmienił się po zapisie",
    ),
    "layers": Text(
        "{path} must hold one layer, it holds: {layers}",
        "{path} musi zawierać jedną warstwę, zawiera: {layers}",
    ),
    "unreadable_layer": Text(
        "The layer of {path} cannot be read: {reason}",
        "Nie można odczytać warstwy {path}: {reason}",
    ),
    "fields": Text(
        "The layer of {path} must have the fields {needed}, it has: {fields}",
        "Warstwa {path} musi mieć pola {needed}, ma: {fields}",
    ),
    "crs": Text(
        "The layer of {path} is in {crs}, not in {needed}",
        "Warstwa {path} jest w układzie {crs}, nie w {needed}",
    ),
    "bad_code": Text(
        "Feature {row} of {path} has no station code of {provider}: {code}",
        "Obiekt {row} pliku {path} nie ma kodu stacji dostawcy {provider}: {code}",
    ),
    "no_geometry": Text(
        "The gauge {station} has no geometry in {path}",
        "Wodowskaz {station} nie ma geometrii w {path}",
    ),
    "geometry_type": Text(
        "The gauge {station} of {path} has a geometry of the type {kind}",
        "Wodowskaz {station} w {path} ma geometrię typu {kind}",
    ),
    "duplicate_codes": Text(
        "{path} names these gauges more than once: {codes}",
        "{path} wymienia te wodowskazy więcej niż raz: {codes}",
    ),
    "not_repairable": Text(
        "The catchment of the gauge {station} is invalid ({reason}) and its repair "
        "leaves no polygon",
        "Zlewnia wodowskazu {station} jest nieprawidłowa ({reason}), a jej naprawa "
        "nie daje wielokąta",
    ),
    "repaired": Text(
        "The published catchment of the gauge {station} ({name}) is an invalid "
        "geometry ({reason}): repaired with GEOS make_valid, its area kept",
        "Opublikowana zlewnia wodowskazu {station} ({name}) jest nieprawidłową "
        "geometrią ({reason}): naprawiono ją funkcją GEOS make_valid, z zachowaniem "
        "powierzchni",
    ),
    "gauge_without_catchment": Text(
        "The gauge {station} of the gauging stations of {source} has no catchment",
        "Wodowskaz {station} z listy wodowskazów {source} nie ma zlewni",
    ),
    "read": Text(
        "Read {count} catchments from Kartograf's store",
        "Odczytano {count} zlewni z magazynu Kartografa",
    ),
    "repaired_count": Text(
        "Repaired {count} invalid geometries",
        "Naprawiono nieprawidłowe geometrie: {count}",
    ),
    "nested": Text(
        "Found {pairs} pairs of a gauge and a gauge upstream of it",
        "Znaleziono {pairs} par wodowskazu i wodowskazu powyżej niego",
    ),
    "projected": Text(
        "Wrote {count} catchments in WGS 84 with their areas and outlines for the map",
        "Zapisano {count} zlewni w WGS 84 z powierzchniami i obrysami do mapy",
    ),
    "unchanged": Text(
        "The catchments are current: {version} was built from these files of "
        "Kartograf's store by this method",
        "Zlewnie są aktualne: {version} zbudowano z tych plików magazynu Kartografa "
        "tą samą metodą",
    ),
    "published": Text(
        "Published the catchments version {version}",
        "Opublikowano wersję zlewni {version}",
    ),
    "plan_missing": Text(
        "No catchments version yet: a build reads {source} {release} from Kartograf's "
        "store",
        "Brak wersji zlewni: budowa odczyta {source} {release} z magazynu Kartografa",
    ),
    "plan_current": Text(
        "The version {version} was built from {source} {release} as Kartograf's store "
        "holds it now",
        "Wersję {version} zbudowano z {source} {release} w takiej postaci, w jakiej "
        "jest teraz w magazynie Kartografa",
    ),
    "plan_newer": Text(
        "Kartograf's store holds other files ({source} {release}) than those of the "
        "version {version}, or the method changed: a build writes a new version",
        "Magazyn Kartografa zawiera inne pliki ({source} {release}) niż te, z których "
        "zbudowano wersję {version}, albo zmieniła się metoda: budowa zapisze nową "
        "wersję",
    ),
    "broken_version": Text(
        "The catchments version {path} is damaged: {reason}",
        "Wersja zlewni {path} jest uszkodzona: {reason}",
    ),
    "missing_file": Text("a file is missing", "brakuje pliku"),
    "checksum_mismatch": Text(
        "{name} differs from its SHA-256",
        "{name} różni się od swojego SHA-256",
    ),
    "unknown_schema": Text(
        "catchments.json is no obserwator-catchments/1 document",
        "catchments.json nie jest dokumentem obserwator-catchments/1",
    ),
    "not_catchments_version": Text(
        "the sidecar is not that of a catchments version",
        "plik metadanych nie należy do wersji zlewni",
    ),
    "version_not_found": Text(
        "No catchments version at {version}",
        "Brak wersji zlewni w {version}",
    ),
    "no_version": Text(
        "The data root holds no catchments of the gauges of {provider}",
        "Katalog danych nie zawiera zlewni wodowskazów dostawcy {provider}",
    ),
    "version_collision": Text(
        "Another catchments version holds the directory {path}",
        "Katalog {path} zajmuje inna wersja zlewni",
    ),
    "station_code": Text(
        "{station} is no station code of {provider}",
        "{station} nie jest kodem stacji dostawcy {provider}",
    ),
    "no_catchment": Text(
        "The gauge {station} has no catchment in {source} {release}",
        "Wodowskaz {station} nie ma zlewni w {source} {release}",
    ),
    "exported": Text(
        "Exported {count} catchments",
        "Wyeksportowano zlewnie: {count}",
    ),
}
