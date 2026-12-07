"""The station view: the map, its bar and legend, the station list, its search and filters, the current measurements („Pomiary bieżące”)."""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    # The station list (src/list.js)
    "stations.list.search_placeholder": Text(
        "Name, river or code", "Nazwa, rzeka albo kod"
    ),
    "stations.list.search_label": Text(
        "Search stations by name, river or code",
        "Szukaj stacji po nazwie, rzece albo kodzie",
    ),
    # The class switch of the sources (hydromet P11, P12; state services S1, S3), shown only
    # where the stations' sources hold both classes: state services and every other source
    "stations.list.class": Text("Source type", "Rodzaj źródła"),
    "stations.list.class_all": Text("All", "Wszystkie"),
    "stations.list.class_state": Text("State services", "Służby państwowe"),
    "stations.list.class_other": Text("Other sources", "Inne źródła"),
    "stations.list.kind": Text("Station kind", "Rodzaj stacji"),
    "stations.list.kind_all": Text("All", "Wszystkie"),
    "stations.list.kind_hydro": Text("Hydrological", "Hydrologiczne"),
    "stations.list.kind_meteo": Text("Meteorological", "Meteorologiczne"),
    # Offered only where a catalog holds groundwater objects (ČHMÚ's, ADR-032; PIG-PIB's
    # points, ADR-035)
    "stations.list.kind_groundwater": Text("Groundwater", "Podziemne"),
    # Offered only where a catalog holds sea platforms (Copernicus Marine's, ADR-047)
    "stations.list.kind_sea": Text("Sea", "Morskie"),
    "stations.list.datasets": Text(
        "Series in the data root", "Szeregi w katalogu danych"
    ),
    "stations.list.active_only": Text("active only", "tylko czynne"),
    # „Pokaż pozostałych dostawców” of an operator's instance (ADR-025, I6): the providers
    # beside the featured one back at full strength, a hidden one too
    "stations.list.others": Text(
        "Show the other providers", "Pokaż pozostałych dostawców"
    ),
    "stations.list.found.one": Text("station", "stacja"),
    "stations.list.found.few": Text("stations", "stacje"),
    "stations.list.found.many": Text("stations", "stacji"),
    "stations.list.found.other": Text("stations", "stacji"),
    "stations.list.on_map": Text("on the map {n}", "na mapie {n}"),
    "stations.list.unlocated": Text("without coordinates {n}", "bez współrzędnych {n}"),
    "stations.list.no_location": Text("no coordinates", "bez współrzędnych"),
    "stations.list.none": Text("No station matches.", "Żadna stacja nie pasuje."),
    "stations.list.clear": Text("Clear the filters", "Wyczyść filtry"),
    "stations.list.more": Text(
        "Show more ({count} of {rest})", "Pokaż kolejne ({count} z {rest})"
    ),
    "stations.catalog_only": Text("only in the catalog", "tylko w katalogu"),
    "stations.inactive": Text("inactive", "nieczynna"),
    # The map (src/map.js)
    "stations.map.label": Text("Station map", "Mapa stacji"),
    # The base-map switcher, the kit's <nogat-basemaps> in its map control „Podkład mapy”
    # (Nogat DEV-15.15, DEV-15.19, ADR-040): the kit's Polish words of BASEMAP_TEXTS and the
    # catalogue's labels, by id with "_" for "-"; the credit stays the catalogue's Polish on
    # every page
    "stations.map.basemaps.control": Text("Base map", "Podkład mapy"),
    "stations.map.basemaps.close": Text("Close", "Zamknij"),
    "stations.map.basemaps.name": Text("Base map", "Podkład kartograficzny"),
    "stations.map.basemaps.none": Text("no base map", "bez podkładu"),
    "stations.map.basemaps.failed": Text(
        "Base map not responding", "Podkład nie odpowiada"
    ),
    "stations.map.basemaps.credit": Text(
        "Show or hide the base map's source", "Pokaż lub ukryj źródło podkładu"
    ),
    "stations.map.basemaps.labels.openfreemap": Text(
        "OpenFreeMap grey", "OpenFreeMap szary"
    ),
    "stations.map.basemaps.labels.gugik_osm": Text(
        "GUGiK's OSM grey (Poland only)", "OSM GUGiK szary (tylko Polska)"
    ),
    "stations.map.basemaps.labels.gugik_ortho": Text(
        "GUGiK's orthophoto", "Ortofotomapa GUGiK"
    ),
    "stations.map.failure": Text(
        "This browser does not draw the map", "Ta przeglądarka nie rysuje mapy"
    ),
    "stations.map.failure_rest": Text(
        "The station list, the station panel and the PMAXTP form still work.",
        "Lista stacji, panel stacji i formularz PMAXTP działają dalej.",
    ),
    "stations.map.zoom": Text("Map zoom", "Powiększenie mapy"),
    "stations.map.zoom_in": Text("Zoom in", "Przybliż"),
    "stations.map.zoom_out": Text("Zoom out", "Oddal"),
    # The tooltip of a point
    "stations.tip.series": Text("series {years}", "szeregi {years}"),
    # A sea platform whose only data in the root are its profiles (ADR-047)
    "stations.tip.profiles": Text("profiles {years}", "profile {years}"),
    "stations.tip.outdated": Text(
        "(state of the last 26 h)", "(stan z ostatnich 26 h)"
    ),
    "stations.tip.water_level": Text("Water level H", "Stan wody H"),
    "stations.tip.discharge": Text("Discharge Q", "Przepływ Q"),
    "stations.tip.flow_stale": Text(
        "(stale: more than 3 h older than the water level)",
        "(nieaktualny: starszy od stanu wody o ponad 3 h)",
    ),
    "stations.tip.water_temperature": Text("Water temperature", "Temperatura wody"),
    "stations.tip.no_values": Text(
        "IMGW-PIB gives no current measurements of this station.",
        "IMGW-PIB nie podaje teraz pomiarów tej stacji.",
    ),
    "stations.tip.precipitation": Text("Precipitation in 10 min", "Opad w 10 min"),
    "stations.tip.air_temperature": Text("Air temperature", "Temperatura powietrza"),
    "stations.tip.wind": Text("Wind (mean)", "Wiatr (średni)"),
    "stations.tip.humidity": Text("Relative humidity", "Wilgotność względna"),
    # hydro.imgw.pl's classes (src/symbols.js): its words, STATUSES.<class>Short
    "stations.state.alarm": Text("Above the alarm level", "Powyżej stanu alarmowego"),
    "stations.state.warning": Text(
        "Above the warning level", "Powyżej stanu ostrzegawczego"
    ),
    "stations.state.high": Text("High water zone", "Strefa stanów wysokich"),
    "stations.state.medium": Text("Medium water zone", "Strefa stanów średnich"),
    "stations.state.low": Text("Low water zone", "Strefa stanów niskich"),
    "stations.state.below": Text(
        "Below the periodic minimum", "Poniżej minimum okresowego"
    ),
    "stations.state.no_data": Text("No water level data", "Brak danych stanu wody"),
    "stations.state.unknown": Text(
        "No characteristic or conventional levels", "Brak stanów charakt. / umownych"
    ),
    "stations.precip.heavy": Text("Heavy precipitation", "Opad intensywny"),
    "stations.precip.some": Text("Precipitation", "Opad"),
    "stations.precip.none": Text("No precipitation", "Brak opadu"),
    "stations.precip.no_data": Text("No precipitation data", "Brak danych opadowych"),
    "stations.precip.heavy_note": Text(
        "at least heavy rain on Chomicz's scale, ≥ {mm} mm in 10 min",
        "co najmniej silny deszcz w skali Chomicza, ≥ {mm} mm w 10 min",
    ),
    "stations.precip.last_10_min": Text("in the last 10 min", "w ostatnich 10 min"),
    # The legend
    "stations.legend.title": Text("Legend", "Legenda"),
    "stations.legend.featured": Text("Stations: {provider}", "Stacje: {provider}"),
    "stations.legend.inactive": Text("inactive (faded)", "nieczynna (blado)"),
    "stations.legend.selected": Text("selected", "wybrana"),
    "stations.legend.others": Text("Other sources", "Pozostałe źródła"),
    "stations.legend.area": Text("service area", "obszar serwisu"),
    # The outline of the class of a station's source (hydromet P13; state services S3, S4),
    # where a catalog holds a station of another source
    "stations.legend.source_state": Text("State service", "Służba państwowa"),
    "stations.legend.source_other": Text("Other source", "Inne źródło"),
    "stations.legend.stations_note": Text(
        "Station shapes and colours as on IMGW-PIB's map hydro.imgw.pl; the view "
        "“Current measurements” shows the water state and the precipitation.",
        "Kształty i kolory stacji jak na mapie hydro.imgw.pl (IMGW-PIB); stan wody "
        "i opad pokazuje widok „Pomiary bieżące”.",
    ),
    "stations.legend.symbols_note": Text(
        "Station shapes and colours as on IMGW-PIB's map hydro.imgw.pl.",
        "Kształty i kolory stacji jak na mapie hydro.imgw.pl (IMGW-PIB).",
    ),
    "stations.legend.sea_note": Text(
        "The rounded square of a sea platform (a tide gauge, a mooring or buoy, an "
        "ADCP current profiler or a river-flow station of Copernicus Marine) is "
        "Obserwator's own.",
        "Zaokrąglony kwadrat platformy morskiej (mareografu, boi lub stacji "
        "kotwiczonej, profilomierza prądów ADCP albo stacji przepływu rzeki "
        "Copernicus Marine) to znak Obserwatora.",
    ),
    "stations.legend.groundwater_note": Text(
        "The diamond of a groundwater object (a borehole or a spring) is Obserwator's "
        "own: hydro.imgw.pl has no such stations.",
        "Romb obiektu wód podziemnych (otworu obserwacyjnego albo źródła) to znak "
        "Obserwatora: hydro.imgw.pl nie ma takich stacji.",
    ),
    "stations.legend.hydro_title": Text(
        "Hydrological stations: water state", "Stacje hydrologiczne: stan wody"
    ),
    "stations.legend.hydro_note": Text(
        "Filled: the state of the measurements of the last 2 hours; hollow centre: "
        "of the last 26 hours.",
        "Pełny: stan z pomiarów ostatnich 2 godzin; pusty środek: z ostatnich "
        "26 godzin.",
    ),
    "stations.legend.meteo_title": Text(
        "Meteorological stations: precipitation in 10 min",
        "Stacje meteorologiczne: opad w 10 min",
    ),
    "stations.legend.meteo_note": Text(
        "Symbols and colours as on hydro.imgw.pl, which classes the precipitation of 6 "
        "hours; here the latest 10-minute total gives the class. Heavy: at least heavy "
        "rain on Chomicz's scale.",
        "Symbole i kolory jak na hydro.imgw.pl, które klasyfikuje opad z 6 godzin; tu "
        "klasę daje ostatnia suma 10-minutowa. Intensywny: co najmniej silny deszcz w "
        "skali Chomicza.",
    ),
    "stations.legend.loading": Text(
        "Fetching the current measurements from IMGW-PIB…",
        "Pobieram pomiary bieżące z IMGW-PIB…",
    ),
    "stations.legend.snapshot": Text(
        "IMGW-PIB snapshot of {time}: {hydro}, {meteo}; refreshed every {minutes} min, "
        "not stored.",
        "Migawka IMGW-PIB z {time}: {hydro}, {meteo}; odświeżana co {minutes} min, "
        "niezapisywana.",
    ),
    "stations.legend.hydro_count.one": Text(
        "{n} hydrological station", "{n} stacja hydrologiczna"
    ),
    "stations.legend.hydro_count.few": Text(
        "{n} hydrological stations", "{n} stacje hydrologiczne"
    ),
    "stations.legend.hydro_count.many": Text(
        "{n} hydrological stations", "{n} stacji hydrologicznych"
    ),
    "stations.legend.hydro_count.other": Text(
        "{n} hydrological stations", "{n} stacji hydrologicznej"
    ),
    "stations.legend.meteo_count.one": Text(
        "{n} meteorological", "{n} meteorologiczna"
    ),
    "stations.legend.meteo_count.few": Text(
        "{n} meteorological", "{n} meteorologiczne"
    ),
    "stations.legend.meteo_count.many": Text(
        "{n} meteorological", "{n} meteorologicznych"
    ),
    "stations.legend.meteo_count.other": Text(
        "{n} meteorological", "{n} meteorologicznej"
    ),
    "stations.legend.last_snapshot": Text(
        "(showing the last snapshot)", "(pokazuję ostatnią migawkę)"
    ),
    "stations.legend.pick": Text("PMAXTP point", "punkt PMAXTP"),
    "stations.legend.pmaxtp_note": Text(
        "Click the map within PMAXTP's bounds ({bounds}). The map draws no PMAXTP grid.",
        "Kliknij mapę w granicach PMAXTP ({bounds}). Mapa nie rysuje siatki PMAXTP.",
    ),
    "stations.legend.borders": Text(
        "Background: the state borders of Poland (PRG, GUGiK) and Czechia (RÚIAN, "
        "ČÚZK).",
        "Tło: granice państwowe Polski (PRG, GUGiK) i Czech (RÚIAN, ČÚZK).",
    ),
    "stations.legend.basemap_failed": Text(
        "The base map did not load: the background is the state borders of Poland "
        "(PRG, GUGiK) and Czechia (RÚIAN, ČÚZK).",
        "Podkład mapy się nie wczytał: tło to granice państwowe Polski (PRG, GUGiK) i "
        "Czech (RÚIAN, ČÚZK).",
    ),
    # The snapshots of api/current, named where one fails
    "stations.source.states": Text(
        "water states (the map of hydro.imgw.pl)", "stany wody (mapa hydro.imgw.pl)"
    ),
    "stations.source.hydro": Text("hydrological measurements", "pomiary hydrologiczne"),
    "stations.source.meteo": Text(
        "meteorological measurements", "pomiary meteorologiczne"
    ),
}
