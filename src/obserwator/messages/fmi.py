"""Messages of FMI's provider ``FMI`` (ADR-048): its parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_gzip": Text(
        "the stored file is no gzip-compressed answer: {problem}",
        "zapisany plik nie jest skompresowaną gzip odpowiedzią: {problem}",
    ),
    "not_xml": Text("it is no XML: {problem}", "to nie jest XML: {problem}"),
    "not_collection": Text(
        "it is no WFS feature collection (wfs:FeatureCollection)",
        "to nie jest kolekcja obiektów WFS (wfs:FeatureCollection)",
    ),
    "station_without_fmisid": Text(
        "a station without its fmisid (gml:identifier)",
        "stacja bez fmisid (gml:identifier)",
    ),
    "bad_position": Text(
        "a station's position (gml:pos) is no latitude and longitude",
        "położenie stacji (gml:pos) nie jest szerokością i długością geograficzną",
    ),
    "no_stations": Text(
        "the list names no station",
        "lista nie wymienia żadnej stacji",
    ),
    "not_coverage": Text(
        "it is no multi-point coverage of daily values (gmlcov:MultiPointCoverage)",
        "to nie jest wielopunktowe pokrycie wartości dobowych "
        "(gmlcov:MultiPointCoverage)",
    ),
    "many_stations": Text(
        "the answer holds more than one station: a year is of one station",
        "odpowiedź zawiera więcej niż jedną stację: rok dotyczy jednej stacji",
    ),
    "other_station": Text(
        "the answer is of the station {found}, not of the fmisid {fmisid} asked",
        "odpowiedź dotyczy stacji {found}, a nie zapytanej fmisid {fmisid}",
    ),
    "other_fields": Text(
        "the answer's parameters are {fields}, not {expected}",
        "parametry odpowiedzi to {fields}, a nie {expected}",
    ),
    "tuples_not_positions": Text(
        "the values (gml:doubleOrNilReasonTupleList) do not match the positions and "
        "parameters",
        "wartości (gml:doubleOrNilReasonTupleList) nie odpowiadają położeniom i "
        "parametrom",
    ),
    "bad_value": Text(
        "a time or a value is no number",
        "czas lub wartość nie jest liczbą",
    ),
    "day_of_other_year": Text(
        "a time is no day (00:00 UTC) of {year}",
        "czas nie jest dniem (00:00 UTC) roku {year}",
    ),
    "query_refused": Text(
        "FMI refused the query {url}: {problem}",
        "FMI odrzucił zapytanie {url}: {problem}",
    ),
    "no_station_list": Text(
        "The raw root {root} holds no station list of {dataset}: it names the stations "
        "and their years",
        "Surowy magazyn {root} nie ma listy stacji {dataset}: wskazuje ona stacje i "
        "ich lata",
    ),
    "files_from_list": Text(
        "The files of {key} are named by the station list a raw root holds: store "
        "check and store sync of a raw root give them",
        "Pliki zbioru {key} wskazuje lista stacji zapisana w surowym magazynie: podają "
        "je store check i store sync surowego magazynu",
    ),
    "station_not_listed": Text(
        "{code}: the stored station list names no meteorological station of this "
        "fmisid for {key}",
        "{code}: zapisana lista stacji nie wymienia stacji meteorologicznej o tym "
        "fmisid dla {key}",
    ),
    "other_file": Text(
        "{url} is no file of FMI's station list or daily years",
        "{url} nie jest plikiem listy stacji ani lat dobowych FMI",
    ),
}
