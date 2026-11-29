"""Messages of CAMELS-PL's adapter and parsers (``providers/pl/camels.py``, ADR-036)."""

from obserwator.messages import Text

MESSAGES = {
    "release_unknown": Text(
        "CAMELS-PL {version} is no release Obserwator supports; supported: {supported}",
        "CAMELS-PL {version} nie jest wydaniem obsługiwanym przez Obserwatora; "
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
        "The option {option} does not apply to the dataset {key}: a CAMELS-PL release "
        "is one ZIP of every gauge, chosen by the option release",
        "Opcja {option} nie dotyczy zbioru {key}: wydanie CAMELS-PL to jeden ZIP "
        "wszystkich wodowskazów, wybierany opcją release",
    ),
    "release_layout": Text(
        "The ZIP of CAMELS-PL {version} ({name}) differs from the release Obserwator "
        "knows: {problem}; nothing was written",
        "ZIP CAMELS-PL {version} ({name}) różni się od wydania znanego Obserwatorowi: "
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
        "Zenodo names CAMELS-PL {version} (record {record}) the newest release; "
        "Obserwator supports {supported} and takes a release only after a patch release "
        "has checked its layout",
        "Zenodo podaje CAMELS-PL {version} (rekord {record}) jako najnowsze wydanie; "
        "Obserwator obsługuje {supported} i przyjmuje wydanie dopiero po sprawdzeniu "
        "jego układu w wydaniu poprawkowym",
    ),
    "concept_failed": Text(
        "The concept record of CAMELS-PL ({url}) could not be read ({error}): a newer "
        "release would not be told",
        "Nie udało się odczytać rekordu koncepcji CAMELS-PL ({url}) ({error}): nowsze "
        "wydanie nie zostałoby zgłoszone",
    ),
    "range_unsupported": Text(
        "{url} answered no range of the ZIP ({status}): its layout is checked after the "
        "whole ZIP is downloaded",
        "{url} nie odpowiedział zakresem ZIP-a ({status}): jego układ zostanie "
        "sprawdzony po pobraniu całego ZIP-a",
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
        "{member}, line {line}: {value} is no IMGW-PIB gauge code (nine digits)",
        "{member}, wiersz {line}: {value} nie jest kodem wodowskazu IMGW-PIB (dziewięć "
        "cyfr)",
    ),
    "needs_series": Text(
        "A CAMELS-PL release ({name}) holds three series and the attributes of its "
        "gauges: series build builds each series, store catalog --provider CAMELS the "
        "attributes, and series export and stations export export them",
        "Wydanie CAMELS-PL ({name}) zawiera trzy serie i atrybuty swoich wodowskazów: "
        "series build buduje każdą serię, store catalog --provider CAMELS atrybuty, a "
        "series export i stations export je eksportują",
    ),
    "no_release_held": Text(
        "The raw root {root} holds no supported CAMELS-PL release: store sync "
        "--datasets pl.camels.release downloads the newest ({version})",
        "Repozytorium surowe {root} nie zawiera obsługiwanego wydania CAMELS-PL: store "
        "sync --datasets pl.camels.release pobiera najnowsze ({version})",
    ),
    "release_source": Text(
        "CAMELS-PL {version}: {file}",
        "CAMELS-PL {version}: {file}",
    ),
    "release_newer": Text(
        "CAMELS-PL {version} is held ({file}): the catalog was built from {built}",
        "Zapisano CAMELS-PL {version} ({file}): katalog zbudowano z {built}",
    ),
    "release_missing": Text(
        "No supported CAMELS-PL release is held: store sync --datasets "
        "pl.camels.release downloads the newest",
        "Brak zapisanego obsługiwanego wydania CAMELS-PL: store sync --datasets "
        "pl.camels.release pobiera najnowsze",
    ),
    "outside_poland": Text(
        "{count} gauges of CAMELS-PL {version} lie outside Poland's border; kept "
        "without a location: {codes}",
        "{count} wodowskazów CAMELS-PL {version} leży poza granicą Polski; zachowano "
        "je bez lokalizacji: {codes}",
    ),
}
