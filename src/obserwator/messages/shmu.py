"""Messages of SHMÚ's provider ``SHMU`` (ADR-050): its parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_json": Text("it is no JSON: {problem}", "to nie jest JSON: {problem}"),
    "not_object": Text("it is no JSON object", "to nie jest obiekt JSON"),
    "arcgis_error": Text(
        "the ArcGIS server answered an error: {problem}",
        "serwer ArcGIS odpowiedział błędem: {problem}",
    ),
    "no_features": Text(
        "it is no ArcGIS answer with a list of features",
        "to nie jest odpowiedź ArcGIS z listą obiektów",
    ),
    "cut": Text(
        "the answer may be cut: ArcGIS says so or it holds {limit} features",
        "odpowiedź może być ucięta: ArcGIS to zgłasza lub zawiera ona {limit} obiektów",
    ),
    "no_attributes": Text(
        "a feature without its attributes",
        "obiekt bez atrybutów (attributes)",
    ),
    "bad_station_id": Text(
        "a station without its climatological indicative of five digits, or one "
        "repeated ({value!r})",
        "stacja bez pięciocyfrowego indykatywu klimatologicznego lub powtórzona "
        "({value!r})",
    ),
    "no_stations": Text(
        "the layer names no station",
        "warstwa nie wymienia żadnej stacji",
    ),
    "no_data": Text(
        "it holds no list of rows (data)",
        "nie zawiera listy wierszy (data)",
    ),
    "bad_row": Text(
        "a row that is no JSON object", "wiersz, który nie jest obiektem JSON"
    ),
    "other_month": Text(
        "a row of the day {value!r}, outside the month {month}",
        "wiersz z dnia {value!r}, spoza miesiąca {month}",
    ),
    "count_differs": Text(
        "the file counts {count} rows and holds {rows}",
        "plik podaje {count} wierszy, a zawiera {rows}",
    ),
    "other_file": Text(
        "{url} is no file of SHMÚ's datasets",
        "{url} nie jest plikiem zbiorów SHMÚ",
    ),
}
