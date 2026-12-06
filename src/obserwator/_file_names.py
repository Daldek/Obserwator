"""
The names of the files Obserwator names for a user (Nogat DEV-19.21, ECO-083).

A GUI's download and a REST attachment are named
``obserwator_<content>_<qualifiers>.<extension>``: the content in English (``stations``,
``series``, ``analyses``, ``pmaxtp``, ``catchment``; ``catchments`` for all of them;
``table`` for a table of the GUI's station panel; ``hec`` for a series in a form of
HEC-RAS or HEC-HMS),
the qualifiers each after ``_`` with identifiers as they are (a dataset key, a station
code, an analysis id, a method) and a provider by its national acronym in lower case
(``imgw``, ``chmu``). Both servers, ``obserwator server`` and ``obserwator gui serve``,
take their names from here, so one file has one name wherever it is downloaded. A unit
of the raw root keeps its name in the store (DEV-19.5), the guides theirs
(``AGENTS.md``, ``llms.txt``). `ascii_text` reduces a name to ASCII where a program
takes no other (HEC-HMS: „No directory or file name should use diacritic marks”).
"""

import unicodedata

from obserwator.datasets import get_dataset, get_provider

__all__ = [
    "analyses_file_name",
    "ascii_text",
    "catchment_file_name",
    "hec_file_name",
    "pmaxtp_file_name",
    "series_file_name",
    "stations_file_name",
    "table_file_name",
]

_TOOL = "obserwator"
# Letters that Unicode does not decompose into a base letter and a mark, by code point:
# l and L with a stroke, d and D with a stroke, o and O with a stroke, sharp s.
_UNDECOMPOSED = str.maketrans(
    {0x142: "l", 0x141: "L", 0x111: "d", 0x110: "D", 0xF8: "o", 0xD8: "O", 0xDF: "ss"}
)


def _name(content: str, *qualifiers: str, extension: str) -> str:
    """``obserwator_<content>[_<qualifier>…].<extension>``."""
    return f"{'_'.join((_TOOL, content, *qualifiers))}.{extension}"


def series_file_name(dataset: str, station: str, extension: str) -> str:
    """
    A station's series: ``obserwator_series_<dataset key>_<station>.<extension>``.

    Parameters
    ----------
    dataset : str
        The dataset's key, slug or alias; the name holds its key.
    station : str
        The station's code.
    extension : str
        ``csv``, ``json`` or ``parquet``.

    Returns
    -------
    str
        For example ``obserwator_series_pl.imgw.meteo_precip_daily_252170380.csv``.
    """
    return _name("series", get_dataset(dataset).key, station, extension=extension)


def stations_file_name(provider: str | None, kind: str | None, extension: str) -> str:
    """
    The stations: ``obserwator_stations[_<provider>][_<kind>].<extension>``.

    Parameters
    ----------
    provider : str or None
        The provider's id; the name holds it in lower case, its national acronym
        (``imgw``, ``chmu``). None for every provider.
    kind : str or None
        ``hydro`` or ``meteo``; None for both.
    extension : str
        ``geojson`` or ``csv``.

    Returns
    -------
    str
        For example ``obserwator_stations_imgw_meteo.csv`` or ``obserwator_stations.geojson``.
    """
    acronym = None if provider is None else get_provider(provider).id.lower()
    parts = (part for part in (acronym, kind) if part)
    return _name("stations", *parts, extension=extension)


def analyses_file_name(station: str, analysis: str | None, extension: str) -> str:
    """
    A station's stored analyses: ``obserwator_analyses_<station>[_<analysis>].<extension>``.

    Parameters
    ----------
    station : str
        The station's code.
    analysis : str or None
        One analysis id (``flood_frequency.Q``); None for all of them.
    extension : str
        ``json`` or ``csv``.

    Returns
    -------
    str
        For example ``obserwator_analyses_149190310_flood_frequency.Q.json``.
    """
    parts = (station,) if analysis is None else (station, analysis)
    return _name("analyses", *parts, extension=extension)


def catchment_file_name(station: str | None, extension: str) -> str:
    """
    A gauge's catchment: ``obserwator_catchment_<station>.<extension>``.

    Parameters
    ----------
    station : str or None
        The gauge's IMGW-PIB code; None for every catchment, named
        ``obserwator_catchments.<extension>``.
    extension : str
        ``geojson`` or ``gpkg``.

    Returns
    -------
    str
        For example ``obserwator_catchment_149190310.gpkg``.
    """
    if station is None:
        return _name("catchments", extension=extension)
    return _name("catchment", station, extension=extension)


def pmaxtp_file_name(
    method: str, latitude: float, longitude: float, extension: str
) -> str:
    """
    PMAXTP of a point: ``obserwator_pmaxtp_<method>_<latitude>_<longitude>.<extension>``.

    Parameters
    ----------
    method : str
        ``POT`` or ``AMP``, as it is.
    latitude, longitude : float
        The point, each with four decimals in the name.
    extension : str
        ``csv`` or ``json``.

    Returns
    -------
    str
        For example ``obserwator_pmaxtp_POT_52.4142_17.4586.csv``.
    """
    return _name(
        "pmaxtp", method, f"{latitude:.4f}", f"{longitude:.4f}", extension=extension
    )


def table_file_name(station: str, table: str, extension: str) -> str:
    """
    A table of the GUI's station panel: ``obserwator_table_<station>_<table>.<extension>``.

    Parameters
    ----------
    station : str
        The station's code.
    table : str
        The table's id, as the page names it (``snow-winters``,
        ``characteristic-Q-winter``): letters, digits, dots, underscores and hyphens.
    extension : str
        ``csv``.

    Returns
    -------
    str
        For example ``obserwator_table_350150500_snow-winters.csv``.
    """
    return _name("table", station, table, extension=extension)


def hec_file_name(dataset: str, station: str, program: str, extension: str) -> str:
    """
    A series in a form of HEC: ``obserwator_hec_<dataset key>_<station>_<program>.<ext>``.

    Parameters
    ----------
    dataset : str
        The dataset's key, slug or alias; the name holds its key.
    station : str
        The station's code.
    program : str
        ``ras`` (HEC-RAS) or ``hms`` (HEC-HMS).
    extension : str
        ``zip`` (the ZIP of ``series hec --form dss``) or ``dss`` (the DSS file in it).

    Returns
    -------
    str
        For example ``obserwator_hec_pl.imgw.hydro_daily_149190310_ras.zip``.
    """
    return _name("hec", get_dataset(dataset).key, station, program, extension=extension)


def ascii_text(text: str) -> str:
    """
    ``text`` in ASCII: letters without their diacritic marks, other characters dropped.

    ``Kłodzko`` becomes ``Klodzko``, ``Žďár nad Sázavou`` ``Zdar nad Sazavou``; the case
    and every ASCII character stay.
    """
    decomposed = unicodedata.normalize("NFKD", text.translate(_UNDECOMPOSED))
    return "".join(char for char in decomposed if char.isascii())
