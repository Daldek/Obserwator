"""Messages of the CAMELS-PL catchments read from Kartograf's store (``store/catchments.py``, ADR-037)."""

from obserwator.messages import Text

MESSAGES = {
    "needs_extra": Text(
        "The catchments need the extra catchments (Kartograf 0.9.0 or newer, shapely, "
        "pyproj, pyogrio); missing: {module}",
        "Zlewnie wymagają dodatku catchments (Kartograf 0.9.0 lub nowszy, shapely, "
        "pyproj, pyogrio); brakuje: {module}",
    ),
    "hint_extra": Text(
        'Install Obserwator with the extra catchments: uv add "obserwator[catchments] '
        '@ git+https://github.com/Daldek/Obserwator.git" --with "kartograf @ '
        'git+https://github.com/Daldek/Kartograf.git@v0.10.1"',
        'Zainstaluj Obserwatora z dodatkiem catchments: uv add "obserwator[catchments] '
        '@ git+https://github.com/Daldek/Obserwator.git" --with "kartograf @ '
        'git+https://github.com/Daldek/Kartograf.git@v0.10.1"',
    ),
    "hint_download": Text(
        "Fetch the catchments of CAMELS-PL into Kartograf's store first: kartograf "
        "hydro download --product camels --country pl --whole-country (give the store "
        "with --kartograf-root, else Kartograf's default store is read)",
        "Najpierw pobierz zlewnie CAMELS-PL do magazynu Kartografa: kartograf hydro "
        "download --product camels --country pl --whole-country (magazyn wskaż przez "
        "--kartograf-root, inaczej czytany jest domyślny magazyn Kartografa)",
    ),
    "hint_build": Text(
        "Build them from Kartograf's store: obserwator catchments build",
        "Zbuduj je z magazynu Kartografa: obserwator catchments build",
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
        "The Kartograf store {root} has no {unit} of {segment}: no CAMELS-PL release "
        "was fetched into it",
        "Magazyn Kartografa {root} nie ma pliku {unit} segmentu {segment}: nie "
        "pobrano do niego żadnego wydania CAMELS-PL",
    ),
    "kartograf_sidecar_unreadable": Text(
        "The sidecar of {path} in Kartograf's store cannot be read",
        "Nie można odczytać pliku metadanych {path} w magazynie Kartografa",
    ),
    "kartograf_file_unexpected": Text(
        "{path} is no file of {dataset} in EPSG:2180 with its release in the sidecar",
        "{path} nie jest plikiem {dataset} w EPSG:2180 z wydaniem w pliku metadanych",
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
        "The layer of {path} must have the fields gauge_id, gauge_name and "
        "water_body_name, it has: {fields}",
        "Warstwa {path} musi mieć pola gauge_id, gauge_name i water_body_name, ma: "
        "{fields}",
    ),
    "crs": Text(
        "The layer of {path} is in {crs}, not in EPSG:2180",
        "Warstwa {path} jest w układzie {crs}, nie w EPSG:2180",
    ),
    "bad_code": Text(
        "Feature {row} of {path} has no IMGW-PIB code of nine digits: {code}",
        "Obiekt {row} pliku {path} nie ma dziewięciocyfrowego kodu IMGW-PIB: {code}",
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
        "The gauge {station} of CAMELS-PL's gauging stations has no catchment",
        "Wodowskaz {station} z listy wodowskazów CAMELS-PL nie ma zlewni",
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
        "No catchments version yet: a build reads CAMELS-PL {release} from Kartograf's "
        "store",
        "Brak wersji zlewni: budowa odczyta CAMELS-PL {release} z magazynu Kartografa",
    ),
    "plan_current": Text(
        "The version {version} was built from CAMELS-PL {release} as Kartograf's store "
        "holds it now",
        "Wersję {version} zbudowano z CAMELS-PL {release} w takiej postaci, w jakiej "
        "jest teraz w magazynie Kartografa",
    ),
    "plan_newer": Text(
        "Kartograf's store holds other files (CAMELS-PL {release}) than those of the "
        "version {version}, or the method changed: a build writes a new version",
        "Magazyn Kartografa zawiera inne pliki (CAMELS-PL {release}) niż te, z których "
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
        "The data root holds no catchments",
        "Katalog danych nie zawiera zlewni",
    ),
    "version_collision": Text(
        "Another catchments version holds the directory {path}",
        "Katalog {path} zajmuje inna wersja zlewni",
    ),
    "station_code": Text(
        "{station} is no IMGW-PIB gauge code of nine digits",
        "{station} nie jest dziewięciocyfrowym kodem wodowskazu IMGW-PIB",
    ),
    "no_catchment": Text(
        "The gauge {station} has no catchment in CAMELS-PL {release}",
        "Wodowskaz {station} nie ma zlewni w CAMELS-PL {release}",
    ),
    "exported": Text(
        "Exported {count} catchments",
        "Wyeksportowano zlewnie: {count}",
    ),
}
