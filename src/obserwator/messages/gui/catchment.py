"""A gauge's catchment (ADR-037, ADR-076): the section „Zlewnia”, the map, the errors."""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    # The server's answers
    "errors.no_catchments": Text(
        "The data root holds no catchments of this provider's gauges.",
        "Katalog danych nie zawiera zlewni wodowskazów tego dostawcy.",
    ),
    "errors.no_catchment": Text(
        "The station {station} has no catchment in {source} {release}.",
        "Stacja {station} nie ma zlewni w {source} {release}.",
    ),
    # The section „Zlewnia” of the station panel
    "station.catchment.title": Text("Catchment", "Zlewnia"),
    "station.catchment.info": Text(
        "The gauge's catchment as CAMELS-PL publishes it: the boundaries made to "
        "IMGW-PIB's order for its gauges.\n\n"
        "The map draws it with a light fill and, faintly, the catchments of the gauges "
        "upstream, which lie within it; the gauges downstream are not drawn. Both choices "
        "at the top of the card hold for the next gauges too.\n\n"
        "The area is measured on the GRS 1980 ellipsoid.",
        "Zlewnia wodowskazu tak, jak publikuje ją CAMELS-PL: granice wykonane na "
        "zamówienie IMGW-PIB dla jego wodowskazów.\n\n"
        "Mapa rysuje ją z lekkim wypełnieniem, a delikatnie także zlewnie wodowskazów "
        "powyżej, które leżą w jej obrębie; wodowskazów poniżej nie rysuje. Oba wybory na "
        "początku karty obowiązują też przy kolejnych wodowskazach.\n\n"
        "Powierzchnia jest mierzona na elipsoidzie GRS 1980.",
    ),
    "station.catchment.info_camels_cz": Text(
        "The gauge's catchment as ČHMÚ's CAMELS-CZ publishes it, for non-commercial use "
        "(CC BY-NC 4.0).\n\n"
        "The map draws it with a light fill and, faintly, the catchments of the gauges "
        "upstream, which lie within it; the gauges downstream are not drawn. Both choices "
        "at the top of the card hold for the next gauges too.\n\n"
        "The area is measured on the GRS 1980 ellipsoid.",
        "Zlewnia wodowskazu tak, jak publikuje ją zbiór CAMELS-CZ instytutu ČHMÚ, do "
        "użytku niekomercyjnego (CC BY-NC 4.0).\n\n"
        "Mapa rysuje ją z lekkim wypełnieniem, a delikatnie także zlewnie wodowskazów "
        "powyżej, które leżą w jej obrębie; wodowskazów poniżej nie rysuje. Oba wybory na "
        "początku karty obowiązują też przy kolejnych wodowskazach.\n\n"
        "Powierzchnia jest mierzona na elipsoidzie GRS 1980.",
    ),
    # The card's choices (ADR-037 erratum of 2026-11-30, #5 and #6)
    "station.catchment.show": Text("Show the catchment", "Pokaż zlewnię"),
    "station.catchment.upstream_only": Text(
        "only this station and the gauges upstream",
        "tylko ta stacja i wodowskazy powyżej",
    ),
    "station.catchment.hidden": Text(
        "The catchment is hidden: the map does not draw it and the card does not show it. "
        "The choice holds for the other gauges too.",
        "Zlewnia jest ukryta: mapa jej nie rysuje, a karta jej nie pokazuje. Wybór dotyczy "
        "też innych wodowskazów.",
    ),
    "station.catchment.loading": Text("Loading the catchment…", "Wczytuję zlewnię…"),
    "station.catchment.none": Text(
        "{source} {release} has no catchment of this station.",
        "{source} {release} nie ma zlewni tej stacji.",
    ),
    "station.catchment.area": Text("Catchment area", "Powierzchnia zlewni"),
    "station.catchment.upstream": Text(
        "Gauges upstream ({count})", "Wodowskazy powyżej ({count})"
    ),
    "station.catchment.upstream_none": Text(
        "No other {source} gauge lies upstream of this one.",
        "Powyżej tego wodowskazu nie ma innego wodowskazu {source}.",
    ),
    "station.catchment.not_in_catalog": Text(
        "Not in the catalogs of this service", "Brak w katalogach serwisu"
    ),
    "station.catchment.release": Text(
        "Catchment boundaries: {source} {release}",
        "Granice zlewni: {source} {release}",
    ),
    "station.catchment.repaired": Text(
        "{source} publishes this boundary as an invalid geometry ({reason}); Obserwator "
        "repaired it and kept its area.",
        "{source} publikuje tę granicę jako niepoprawną geometrię ({reason}); "
        "Obserwator ją naprawił, zachowując powierzchnię.",
    ),
    "station.catchment.simplified": Text(
        "The map draws the boundaries simplified within {tolerance} m; the files hold "
        "them at full resolution.",
        "Mapa rysuje granice uproszczone z tolerancją {tolerance} m; pliki zawierają je "
        "w pełnej rozdzielczości.",
    ),
    "station.catchment.files": Text("Download the catchment", "Pobierz granice zlewni"),
    # The legend of „Stacje” while a catchment is drawn
    "stations.legend.catchment": Text(
        "Catchment of the station", "Zlewnia wybranej stacji"
    ),
    "stations.legend.upstream": Text(
        "Catchments upstream", "Zlewnie wodowskazów powyżej"
    ),
    # The list „Stacje” while „tylko ta stacja i wodowskazy powyżej” is on (#6)
    "stations.list.upstream_only": Text(
        "Only {name} and the gauges upstream of it",
        "Tylko {name} i wodowskazy powyżej",
    ),
    "stations.list.upstream_off": Text(
        "Show the other stations", "Pokaż pozostałe stacje"
    ),
}
