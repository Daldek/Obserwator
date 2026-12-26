"""Messages of ``api/ogcapi.py``: the OGC API – Features of ``obserwator server`` (ADR-044)."""

from obserwator.messages import Text

MESSAGES = {
    "landing_description": Text(
        "The stations of the data providers this server serves and their latest "
        "readings, as OGC API – Features (Part 1: Core, GeoJSON, OpenAPI 3.0) in CRS84",
        "Stacje dostawców danych udostępnianych przez ten serwer i ich ostatnie "
        "odczyty jako OGC API – Features (część 1: Core, GeoJSON, OpenAPI 3.0) w CRS84",
    ),
    "stations_title": Text("Stations: {provider}", "Stacje: {provider}"),
    "stations_description": Text(
        "The stations of the current {provider} station catalog of the server's data "
        "root: a point per station (none without a location), the station's code as "
        "the feature's id, the catalog's properties (an object or a list as JSON "
        "text), datasets and profiles, the series and the profiles that hold the "
        "station, joined with ;, and first_year and last_year of its record.",
        "Stacje z bieżącego katalogu stacji {provider} w magazynie serwera: punkt "
        "każdej stacji (bez punktu, gdy nie ma położenia), kod stacji jako "
        "identyfikator obiektu, właściwości z katalogu (obiekt lub lista jako tekst "
        "JSON), datasets i profiles, szeregi i profile zawierające stację, "
        "rozdzielone znakiem ;, oraz first_year i last_year jej zapisu.",
    ),
    "latest_title": Text(
        "Latest readings: {provider}, {kind}", "Ostatnie odczyty: {provider}, {kind}"
    ),
    "latest_description": Text(
        "operational data, unverified: the latest readings of the {provider} stations "
        "(kind: {kind}) from the server's snapshot of its current data, at most 10 "
        "minutes old; a point per station of the catalog with a reading, the value, "
        "unit and time (UTC) of each variable and, of a sum, its period (ISO 8601), the "
        "tier and fetched_at, the time of the snapshot.",
        "dane operacyjne, niezweryfikowane: ostatnie odczyty stacji {provider} "
        "(rodzaj: {kind}) z migawki danych bieżących serwera, najwyżej "
        "dziesięciominutowej; punkt każdej stacji katalogu z odczytem, wartość, "
        "jednostka i czas (UTC) każdej zmiennej, a sumy także jej okres (ISO 8601), "
        "poziom weryfikacji (tier) i fetched_at, czas migawki.",
    ),
    "kind_hydro": Text("hydrological", "hydrologiczne"),
    "kind_meteo": Text("meteorological", "meteorologiczne"),
    "kind_groundwater": Text("hydrogeological", "hydrogeologiczne"),
    "no_collection": Text(
        "There is no collection {collection}", "Nie ma kolekcji {collection}"
    ),
    "no_feature": Text(
        "There is no feature {feature} in the collection {collection}",
        "Nie ma obiektu {feature} w kolekcji {collection}",
    ),
    "hint_collections": Text(
        "GET /ogcapi/collections lists the collections this server serves",
        "GET /ogcapi/collections wypisuje kolekcje udostępniane przez ten serwer",
    ),
    "hint_features": Text(
        "GET /ogcapi/collections/{collection}/items lists the features of the collection",
        "GET /ogcapi/collections/{collection}/items wypisuje obiekty tej kolekcji",
    ),
    "unknown_parameter": Text(
        "Unknown parameter {name!r}; available: {allowed}",
        "Nieznany parametr {name!r}; dostępne: {allowed}",
    ),
    "bad_format": Text(
        "The parameter f takes only json: {value}",
        "Parametr f przyjmuje wyłącznie json: {value}",
    ),
    "bad_limit": Text(
        "The parameter limit is a whole number from 1: {value}",
        "Parametr limit to liczba całkowita od 1: {value}",
    ),
    "bad_offset": Text(
        "The parameter offset is a whole number from 0: {value}",
        "Parametr offset to liczba całkowita od 0: {value}",
    ),
    "bad_bbox": Text(
        "The parameter bbox is 4 or 6 numbers in CRS84 (west, south, east, north), "
        "longitudes from -180 to 180, latitudes from -90 to 90 and the south not "
        "above the north: {value}",
        "Parametr bbox to 4 albo 6 liczb w CRS84 (zachód, południe, wschód, północ), "
        "długości od -180 do 180, szerokości od -90 do 90, południe nie dalej na "
        "północ niż północ: {value}",
    ),
    "bad_datetime": Text(
        "The parameter datetime is an RFC 3339 date-time or an interval of two, "
        "either end open as .. or empty: {value}",
        "Parametr datetime to data i czas RFC 3339 albo przedział dwóch, którego "
        "jeden koniec może być otwarty jako .. albo pusty: {value}",
    ),
}
