"""
Messages of the CAMELS family's adapters and parsers (ADR-036, ADR-073).

``{data}`` is the dataset: CAMELS-PL, CAMELS-CZ.
"""

from obserwator.messages import Text

MESSAGES = {
    "release_unknown": Text(
        "{data} {version} is no release Obserwator supports; supported: {supported}",
        "{data} {version} nie jest wydaniem obsługiwanym przez Obserwatora; "
        "obsługiwane: {supported}",
    ),
    "release_refused": Text(
        "CAMELS-PL {version} (Zenodo record {record}) is refused: its ZIP has another "
        "layout (the root CAMELS-PL/, other file names) and its record another licence "
        "(CC BY-NC 4.0); supported: {supported}",
        "CAMELS-PL {version} (rekord Zenodo {record}) jest odrzucane: jego ZIP ma inny "
        "układ (katalog główny CAMELS-PL/, inne nazwy plików), a rekord inną licencję "
        "(CC BY-NC 4.0); obsługiwane: {supported}",
    ),
    "release_refused_cz": Text(
        "CAMELS-CZ {version} is refused: that Zenodo record holds no files or a .tgz, "
        "which nothing reads in place, and a newer record replaced it; supported: "
        "{supported}",
        "CAMELS-CZ {version} jest odrzucane: ten rekord Zenodo nie ma plików albo ma "
        "plik .tgz, którego nic nie czyta na miejscu, a zastąpił go nowszy rekord; "
        "obsługiwane: {supported}",
    ),
    "release_hint": Text(
        "Give one of the supported releases ({supported}), or none for the newest",
        "Podaj jedno z obsługiwanych wydań ({supported}) albo żadne, by wybrać najnowsze",
    ),
    "release_option": Text(
        "The option release applies only to a dataset published as releases "
        "({keys}), not to {key}",
        "Opcja release dotyczy tylko zbioru publikowanego jako wydania ({keys}), nie "
        "zbioru {key}",
    ),
    "no_option": Text(
        "The option {option} does not apply to the dataset {key}: a CAMELS release "
        "is one ZIP of every gauge, chosen by the option release",
        "Opcja {option} nie dotyczy zbioru {key}: wydanie CAMELS to jeden ZIP "
        "wszystkich wodowskazów, wybierany opcją release",
    ),
    "release_layout": Text(
        "The ZIP of {data} {version} ({name}) differs from the release Obserwator "
        "knows: {problem}; nothing was written",
        "ZIP {data} {version} ({name}) różni się od wydania znanego Obserwatorowi: "
        "{problem}; niczego nie zapisano",
    ),
    "layout_size": Text(
        "its length is {size} bytes, not {expected}",
        "jego długość to {size} bajtów, nie {expected}",
    ),
    "layout_checksum": Text(
        "its {algorithm} is {found}, not {expected}",
        "jego {algorithm} to {found}, nie {expected}",
    ),
    "layout_no_zip": Text("it is no ZIP archive", "nie jest archiwum ZIP"),
    "layout_member_missing": Text(
        "no member matches {pattern}",
        "żaden element nie pasuje do {pattern}",
    ),
    "layout_member_twice": Text(
        "{count} members match {pattern}",
        "{count} elementy pasują do {pattern}",
    ),
    "layout_header": Text(
        "the header of {member} is not {expected}",
        "nagłówek {member} nie jest {expected}",
    ),
    "layout_attribute_header": Text(
        "the first column of {member} is not gauge_id",
        "pierwsza kolumna {member} nie jest gauge_id",
    ),
    "layout_gauges": Text(
        "the folders of {first} and {second} hold other gauges",
        "foldery {first} i {second} zawierają inne wodowskazy",
    ),
    "release_layout_hint": Text(
        "A new or changed release enters Obserwator by a patch release after its "
        "layout is checked; until then use a supported one ({supported})",
        "Nowe lub zmienione wydanie wchodzi do Obserwatora w wydaniu poprawkowym po "
        "sprawdzeniu jego układu; do tego czasu użyj obsługiwanego ({supported})",
    ),
    "newer_release": Text(
        "Zenodo names {data} {version} (record {record}) the newest release; "
        "Obserwator supports {supported} and takes a release only after a patch release "
        "has checked its layout",
        "Zenodo podaje {data} {version} (rekord {record}) jako najnowsze wydanie; "
        "Obserwator obsługuje {supported} i przyjmuje wydanie dopiero po sprawdzeniu "
        "jego układu w wydaniu poprawkowym",
    ),
    "concept_failed": Text(
        "The concept record of {data} ({url}) could not be read ({error}): a newer "
        "release would not be told",
        "Nie udało się odczytać rekordu koncepcji {data} ({url}) ({error}): nowsze "
        "wydanie nie zostałoby zgłoszone",
    ),
    "bad_number": Text(
        "{member}, line {line}: the column {column} holds {value}, no number",
        "{member}, wiersz {line}: kolumna {column} zawiera {value}, nie liczbę",
    ),
    "bad_date": Text(
        "{member}, line {line}: {value} is no date (YYYY-MM-DD)",
        "{member}, wiersz {line}: {value} nie jest datą (RRRR-MM-DD)",
    ),
    "bad_row": Text(
        "{member}, line {line}: {found} columns, not {expected}",
        "{member}, wiersz {line}: {found} kolumn, nie {expected}",
    ),
    "gauge_twice": Text(
        "{member}: the gauge {gauge} appears twice",
        "{member}: wodowskaz {gauge} występuje dwa razy",
    ),
    "bad_gauge": Text(
        "{member}, line {line}: {value} is no gauge of {data}",
        "{member}, wiersz {line}: {value} nie jest wodowskazem {data}",
    ),
    "bad_code_table": Text(
        "{member} gives no station number of every gauge",
        "{member} nie podaje numeru stacji każdego wodowskazu",
    ),
    "gauge_without_code": Text(
        "The gauge {gauge} is left out: the release gives its attributes but no "
        "station number, catchment or series",
        "Wodowskaz {gauge} pominięto: wydanie podaje jego atrybuty, ale nie numer "
        "stacji, zlewnię ani szereg",
    ),
    "gauge_of_other_station": Text(
        "The gauge {gauge} is left out: the release gives it the station number of "
        "another gauge, whose name holds that number",
        "Wodowskaz {gauge} pominięto: wydanie podaje dla niego numer stacji innego "
        "wodowskazu, którego nazwa zawiera ten numer",
    ),
    "gauge_not_in_catalog": Text(
        "The gauge {code} is not in the station catalog of its provider: its "
        "attributes join no station",
        "Wodowskazu {code} nie ma w katalogu stacji jego dostawcy: jego atrybuty nie "
        "dołączają do żadnej stacji",
    ),
    "gauge_far": Text(
        "The gauge {code} lies {distance} km from its station in the provider's catalog",
        "Wodowskaz {code} leży {distance} km od swojej stacji w katalogu dostawcy",
    ),
    "needs_series": Text(
        "A CAMELS release ({name}) holds series and the attributes of its "
        "gauges: series build builds each series, stations build --provider {provider} the "
        "attributes, and series export and stations export export them",
        "Wydanie CAMELS ({name}) zawiera serie i atrybuty swoich wodowskazów: "
        "series build buduje każdą serię, stations build --provider {provider} atrybuty, a "
        "series export i stations export je eksportują",
    ),
    "no_release_held": Text(
        "The raw root {root} holds no supported {data} release: store sync "
        "--datasets {dataset} downloads the newest ({version})",
        "Repozytorium surowe {root} nie zawiera obsługiwanego wydania {data}: store "
        "sync --datasets {dataset} pobiera najnowsze ({version})",
    ),
    "release_source": Text(
        "{data} {version}: read the attributes of {file}",
        "{data} {version}: odczytano atrybuty z {file}",
    ),
}
