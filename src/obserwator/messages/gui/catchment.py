"""A gauge's CAMELS-PL catchment (ADR-037): the section „Zlewnia”, the map, the errors."""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    # The server's answers
    "errors.no_catchments": Text(
        "The data root holds no catchments.",
        "Katalog danych nie zawiera zlewni.",
    ),
    "errors.no_catchment": Text(
        "The station {station} has no catchment in CAMELS-PL {release}.",
        "Stacja {station} nie ma zlewni w CAMELS-PL {release}.",
    ),
    # The section „Zlewnia” of the station panel
    "station.zlewnia.title": Text("Catchment", "Zlewnia"),
    "station.zlewnia.info": Text(
        "The gauge's catchment as CAMELS-PL publishes it: the boundaries made to "
        "IMGW-PIB's order for its gauges.\n\n"
        "The map draws it with a light fill and, faintly, the catchments of the gauges "
        "upstream, which lie within it; the gauges downstream are not drawn.\n\n"
        "The area is measured on the GRS 1980 ellipsoid.",
        "Zlewnia wodowskazu tak, jak publikuje ją CAMELS-PL: granice wykonane na "
        "zamówienie IMGW-PIB dla jego wodowskazów.\n\n"
        "Mapa rysuje ją z lekkim wypełnieniem, a delikatnie także zlewnie wodowskazów "
        "powyżej, które leżą w jej obrębie; wodowskazów poniżej nie rysuje.\n\n"
        "Powierzchnia jest mierzona na elipsoidzie GRS 1980.",
    ),
    "station.zlewnia.loading": Text("Loading the catchment…", "Wczytuję zlewnię…"),
    "station.zlewnia.none": Text(
        "CAMELS-PL {release} has no catchment of this station.",
        "CAMELS-PL {release} nie ma zlewni tej stacji.",
    ),
    "station.zlewnia.area": Text("Catchment area", "Powierzchnia zlewni"),
    "station.zlewnia.upstream": Text(
        "Gauges upstream ({count})", "Wodowskazy powyżej ({count})"
    ),
    "station.zlewnia.upstream_none": Text(
        "No other CAMELS-PL gauge lies upstream of this one.",
        "Powyżej tego wodowskazu nie ma innego wodowskazu CAMELS-PL.",
    ),
    "station.zlewnia.not_in_catalog": Text(
        "Not in the catalogs of this service", "Brak w katalogach serwisu"
    ),
    "station.zlewnia.release": Text(
        "Catchment boundaries: CAMELS-PL {release}",
        "Granice zlewni: CAMELS-PL {release}",
    ),
    "station.zlewnia.repaired": Text(
        "CAMELS-PL publishes this boundary as an invalid geometry ({reason}); Obserwator "
        "repaired it and kept its area.",
        "CAMELS-PL publikuje tę granicę jako niepoprawną geometrię ({reason}); "
        "Obserwator ją naprawił, zachowując powierzchnię.",
    ),
    "station.zlewnia.simplified": Text(
        "The map draws the boundaries simplified within {tolerance} m; the files hold "
        "them at full resolution.",
        "Mapa rysuje granice uproszczone z tolerancją {tolerance} m; pliki zawierają je "
        "w pełnej rozdzielczości.",
    ),
    "station.zlewnia.files": Text("Download the catchment", "Pobierz granice zlewni"),
    # The legend of „Stacje” while a catchment is drawn
    "stations.legend.catchment": Text(
        "Catchment of the station", "Zlewnia wybranej stacji"
    ),
    "stations.legend.upstream": Text(
        "Catchments upstream", "Zlewnie wodowskazów powyżej"
    ),
}
