"""The conventions of the providers' data that Obserwator implements (Nogat CMP-1.8).

``TIER_B`` has one ``TierBSpec`` per family of a provider's files and per rule of a
build. Its ``convention`` has four parts in a fixed order: ``Day`` (which hours a day or
an hour has, and its zone), ``Gaps`` (codes of gaps and flags), ``Sums`` (which sums and
means are made, and the factors) and ``Order`` (which of two sources wins); ``none``
where a part does not apply. ``DELEGATED`` has the computations left to a library
(CMP-1.2).

``python -m scripts.generate_formulas`` writes ``docs/FORMULAS.md`` from both, and
``tests/unit/test_cmp.py`` runs the control case of each spec
(``tests/fixtures/control/<name>/``). The program itself reads neither: the shared
module (``scripts/nogat_formulas.py``, a byte-for-byte copy) needs numpy, which
Obserwator's core does not have.
"""

from fractions import Fraction
from typing import Final

from scripts.nogat_formulas import Constant, Delegated, Source, TierBSpec

_IMGW: Final = "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/"
_ADR: Final = "https://github.com/Daldek/Obserwator/blob/main/docs/DECISIONS.md"
_NOTES: Final = "https://github.com/Daldek/Obserwator/blob/main/docs/providers/"


def _convention(*, day: str, gaps: str, sums: str, order: str) -> str:
    """The four parts of a convention, in their fixed order."""
    return f"Day: {day}; Gaps: {gaps}; Sums: {sums}; Order: {order}"


def _imgw(what: str, folder: str) -> Source:
    return Source(
        citation="IMGW-PIB, public data, descriptions of the files' columns",
        locator=what,
        url=f"{_IMGW}{folder}/",
    )


def _note(provider: str, name: str, section: str) -> Source:
    return Source(
        citation=f"{name}, as recorded in the provider's note",
        locator=section,
        url=f"{_NOTES}{provider}.md",
    )


def _decision(number: str, locator: str) -> Source:
    return Source(citation=f"Obserwator, decision {number}", locator=locator, url=_ADR)


def _constant(
    name: str, value: float | Fraction, unit: str, source: Source
) -> Constant:
    return Constant(name=name, value=value, unit=unit, source=source)


_HYDRO_CODES: Final = _imgw("codes of missing values", "dane_hydrologiczne")
_CODES: Final = (
    _constant("missing_level", 9999.0, "cm", _HYDRO_CODES),
    _constant("missing_discharge", 99999.999, "m3/s", _HYDRO_CODES),
    _constant("missing_water_temperature", 99.9, "degC", _HYDRO_CODES),
)
_HYDRO_DATE: Final = (
    "the file gives the hydrological year and its month, 1 = November of the year "
    "before, 12 = October"
)
_METEO_DAY: Final = (
    "the date of the file; the hours of a daily sum, mean or extreme are not documented"
)
_METEO_GAPS: Final = (
    "status 8 is no value, status 9 is no phenomenon and gives 0; any other status "
    "leaves the value; "
)

TIER_B: Final[tuple[TierBSpec, ...]] = (
    # --- IMGW-PIB -----------------------------------------------------------------
    TierBSpec(
        name="imgw_hydro_daily",
        function="obserwator._parsing.hydro.normalize_hydro_archive",
        definition="Daily water level, discharge and water temperature of IMGW-PIB",
        convention=_convention(
            day=f"{_HYDRO_DATE}; from 2009-11-01 the level is the mean of 00:00 "
            "to 23:00 UTC, before that its hours are not known (it agrees with the reading "
            "of 06:00 UTC on a quarter to a half of the days); the hours of the "
            "daily discharge are not documented",
            gaps="9999 (level), 99999.999 (discharge) and 99.9 (temperature) are no "
            "value",
            sums="none; cm, m3/s and degC as published",
            order="none",
        ),
        source=_HYDRO_CODES,
        constants=_CODES,
    ),
    TierBSpec(
        name="imgw_hydro_monthly",
        function="obserwator._parsing.hydro.normalize_hydro_archive",
        definition="Monthly lowest, mean and highest values of IMGW-PIB's hydrology",
        convention=_convention(
            day=f"{_HYDRO_DATE}; a record has the first day of its calendar month",
            gaps="the codes of the daily files",
            sums="none: the rows 1, 2 and 3 are IMGW-PIB's lowest, mean and highest",
            order="none",
        ),
        source=_HYDRO_CODES,
        constants=_CODES,
    ),
    TierBSpec(
        name="imgw_hydro_half_years",
        function="obserwator._parsing.hydro.normalize_hydro_archive",
        definition="Half-year and yearly characteristics of IMGW-PIB's hydrology",
        convention=_convention(
            day="period 13 is the winter (November to April, dated November 1), 14 the "
            "summer (May to October, dated May 1), 15 the hydrological year (dated "
            "November 1); an extreme has its first and last time, to the hour where "
            "the row has one; the zone of the hours is not documented",
            gaps="the codes of the daily files",
            sums="none: the values are IMGW-PIB's; several rows of one extreme are "
            "its occurrences",
            order="none",
        ),
        source=_HYDRO_CODES,
        constants=_CODES,
    ),
    TierBSpec(
        name="imgw_telemetry_hours",
        function="obserwator.store.subdaily._telemetry",
        definition="Hourly values of IMGW-PIB's telemetry archive",
        convention=_convention(
            day="times are UTC; the record at minute 00 is the hour's value, the "
            "records at 10 to 50 minutes are left out",
            gaps="999 is no value, unless a 10-minute record beside it is near it and "
            "shows that it is one",
            sums="none",
            order="the last row of an hour in the file",
        ),
        source=_note("imgw", "IMGW-PIB", "999 in the telemetry"),
        constants=(
            _constant(
                "missing_telemetry",
                999.0,
                "cm",
                _note("imgw", "IMGW-PIB", "999 in the telemetry"),
            ),
        ),
    ),
    TierBSpec(
        name="imgw_operational_hours",
        function="obserwator.store.subdaily._hydro_back",
        definition="Hourly values of IMGW-PIB's operational service",
        convention=_convention(
            day="times are UTC; the entry at minute 00 is the hour's value; only the "
            "days before the UTC day of the answer, which are closed",
            gaps="null is no value",
            sums="none",
            order="the later answer of an hour",
        ),
        source=_decision("ADR-031", "sub-daily series, operational tier"),
    ),
    TierBSpec(
        name="imgw_climate_daily",
        function="obserwator._parsing.meteo.normalize_meteo_archive",
        definition="Daily values of IMGW-PIB's climatological stations (k_d)",
        convention=_convention(
            day=_METEO_DAY,
            gaps=_METEO_GAPS + "a negative snow cover is no value; a day without a row "
            "is missing in every variable",
            sums="none: the daily values are IMGW-PIB's",
            order="none",
        ),
        source=_imgw("k_d_format.txt", "dane_meteorologiczne/dobowe/klimat"),
    ),
    TierBSpec(
        name="imgw_precipitation_daily",
        function="obserwator._parsing.meteo.normalize_meteo_archive",
        definition="Daily precipitation and snow of IMGW-PIB's rain gauges (o_d)",
        convention=_convention(
            day=_METEO_DAY,
            gaps=_METEO_GAPS + "a day without a row in a month with rows is a day "
            "without the phenomenon and gives 0; a month without a row is missing",
            sums="the first sum after days of status 8 covers them too and has the "
            "flag accumulated; it is not divided",
            order="none",
        ),
        source=_imgw("o_d_format.txt", "dane_meteorologiczne/dobowe/opad"),
    ),
    TierBSpec(
        name="imgw_synop_daily",
        function="obserwator._parsing.meteo.normalize_synop_archive",
        definition="Daily values of IMGW-PIB's synoptic stations (s_d, s_d_t)",
        convention=_convention(
            day=_METEO_DAY,
            gaps=_METEO_GAPS + "a day without a row is missing in every variable",
            sums="none: the daily values are IMGW-PIB's",
            order="the two files of an archive give different variables of one day",
        ),
        source=_imgw("s_d_format.txt", "dane_meteorologiczne/dobowe/synop"),
    ),
    TierBSpec(
        name="imgw_synop_terms",
        function="obserwator._parsing.meteo.synop_term_points",
        definition="Values at the observation times of IMGW-PIB's synoptic stations "
        "(s_t)",
        convention=_convention(
            day="the hours of the file are UTC; a value is the observation at its hour, "
            "the precipitation the sum of the 6 hours that end there",
            gaps="status 8 and an empty value are no value; status 9 is no phenomenon "
            "and gives 0 for the wind and the precipitation, no value for the rest; "
            "the direction 999 is a variable wind: no direction, wind_variable 1; the "
            "direction 0 at the speed 0 is a calm, no phenomenon; a gust of 0 without "
            "a status is no value",
            sums="none",
            order="a station's own file over its rows in a monthly file of the whole "
            "country",
        ),
        source=_imgw("s_t_format.txt", "dane_meteorologiczne/terminowe/synop"),
    ),
    # --- ČHMÚ ---------------------------------------------------------------------
    TierBSpec(
        name="chmu_hydro_daily",
        function="obserwator._parsing.chmu.parse_chmu_hydro_daily",
        definition="Daily level, discharge and water temperature of ČHMÚ",
        convention=_convention(
            day="the date of the row's DT (Z); the discharge equals the mean of the "
            "hours labelled 00 to 23 Z of that date; whether the label is UTC or fixed "
            "CET is not confirmed",
            gaps="null is no value; a day without a row of a series has no such "
            "variable",
            sums="none; HD in cm, QD in m3/s, TD in degC as published",
            order="none",
        ),
        source=_note("chmu", "ČHMÚ", "whole note"),
    ),
    TierBSpec(
        name="chmu_hydro_hours",
        function="obserwator.store.subdaily._chmu_hourly",
        definition="Hourly level and discharge of ČHMÚ",
        convention=_convention(
            day="DT is UTC; the row at minute 00 is the hour's value",
            gaps="null is no value",
            sums="none; HH in cm, QH in m3/s as published",
            order="none",
        ),
        source=_decision("ADR-031", "sub-daily series, ČHMÚ"),
    ),
    TierBSpec(
        name="chmu_meteo_daily",
        function="obserwator._parsing.chmu.parse_chmu_meteo_daily",
        definition="Daily precipitation, temperature and snow of ČHMÚ's stations",
        convention=_convention(
            day="the date of the row's DT; precipitation from the morning term (06:00 "
            "UTC) of the day to that of the next; the extremes from 20:00 UTC of the "
            "day before to 20:00 of the day; the mean is ČHMÚ's row AVG, "
            "(T06 + T13 + 2 T20) / 4, the terms are left out; older records have the "
            "station's terms of their time",
            gaps="an empty VALUE is no value; 0 of precipitation or snow is no "
            "phenomenon, but with a FLAG (T trace, N) it stays a measured 0; FLAG and "
            "QUALITY are kept beside the value",
            sums="none; mm, degC and cm as published",
            order="none",
        ),
        source=_note("chmu", "ČHMÚ", "whole note"),
    ),
    TierBSpec(
        name="chmu_groundwater",
        function="obserwator._parsing.chmu.parse_chmu_groundwater",
        definition="Daily or weekly groundwater levels and spring yields of ČHMÚ",
        convention=_convention(
            day="the date of the row's DT; a weekly value is one reading at its own date",
            gaps="null is no value",
            sums="none; levels in m above sea level, yields in l/s as published",
            order="none",
        ),
        source=_decision("ADR-032", "groundwater of ČHMÚ"),
    ),
    # --- Copernicus Marine, FMI, SMHI, Syke ----------------------------------------
    TierBSpec(
        name="cmems_hours",
        function="obserwator._parsing.cmems.read_month",
        definition="Hourly values of Copernicus Marine's stations in the Baltic Sea",
        convention=_convention(
            day="TIME is days since 1950-01-01 UTC; a record belongs to the nearest "
            "full hour within half an hour, of two equally near to the earlier",
            gaps="only the QC flags 1 and 2 count, any other flag and a fill value "
            "give no value; an hour without a record within half an hour is left out",
            sums="none: one record is the hour's value",
            order="the record nearest the hour",
        ),
        source=_note("cmems", "Copernicus Marine", "Quantities"),
        constants=(
            _constant(
                "seconds_per_day",
                Fraction(86_400),
                "s",
                Source(citation="BIPM, SI Brochure, 9th ed. (2019)", locator="table 8"),
            ),
        ),
    ),
    TierBSpec(
        name="fmi_daily",
        function="obserwator._parsing.fmi.daily_records",
        definition="Daily precipitation, temperature and snow of FMI's stations",
        convention=_convention(
            day="the date FMI gives; precipitation from 06:00 UTC of the day to 06:00 "
            "UTC of the next, the extremes from 18:00 UTC of the day before to 18:00 "
            "UTC, snow at 06:00 UTC, the mean of usually 4 or 8 observations",
            gaps="NaN is no value; -1 of precipitation or snow is no phenomenon and "
            "gives 0; 0 is a measured 0",
            sums="none; mm, degC and cm as published",
            order="none",
        ),
        source=_note("fmi", "FMI", "Quantities"),
    ),
    TierBSpec(
        name="smhi_daily",
        function="obserwator._parsing.smhi.daily_records",
        definition="Daily values of SMHI's meteorological and hydrological stations",
        convention=_convention(
            day="meteorology: the day SMHI names (Representativt dygn): precipitation "
            "from 06:00 UTC of the day to 06:00 of the next, the mean of 00 to 24 UTC, "
            "the extremes of the hours each row gives, snow at 06:00 UTC; hydrology: "
            "the day of UTC+2, all year",
            gaps="a day without a row has no record; the quality (G, Y, O) is kept "
            "beside the value",
            sums="snow depth is published in m and sunshine in s: times 100 to cm, "
            "divided by 3600 to h",
            order="of two rows of one day the one of the better quality, G before Y "
            "before O; two different values of one quality are a conflict that stops "
            "the build",
        ),
        source=_note("smhi", "SMHI", "Quantities"),
        constants=(
            _constant(
                "centimetres_per_metre",
                Fraction(100),
                "cm",
                Source(citation="BIPM, SI Brochure, 9th ed. (2019)", locator="table 7"),
            ),
            _constant(
                "hours_per_second",
                Fraction(1, 3600),
                "h",
                Source(citation="BIPM, SI Brochure, 9th ed. (2019)", locator="table 8"),
            ),
        ),
    ),
    TierBSpec(
        name="syke_daily",
        function="obserwator._parsing.syke.daily_records",
        definition="Daily level, discharge and water temperature of Syke's sites",
        convention=_convention(
            day="the date of Aika; whether a Finnish or a UTC day is not documented",
            gaps="a null Arvo is no value; a value whose flag names a model is left "
            "out; the code of any other flag (LippuKoodi) is kept beside the value",
            sums="none; cm, m3/s and degC as published",
            order="none",
        ),
        source=_note("syke", "Syke", "Quantities"),
    ),
    TierBSpec(
        name="syke_position",
        function="obserwator._parsing.syke.tm35fin_to_wgs84",
        definition="Longitude and latitude of a site from ETRS-TM35FIN (EPSG:3067)",
        convention=_convention(
            day="none",
            gaps="none",
            sums="Krüger's series to the third order on GRS80, zone 35 with the scale "
            "0.9996 and the false easting 500 000 m, rounded to 6 decimals; ETRS89 is "
            "taken as WGS84",
            order="northing before easting in the arguments, longitude before "
            "latitude in the result",
        ),
        source=Source(
            citation="IOGP, Geomatics Guidance Note 7, part 2",
            locator="3.5.3 Transverse Mercator",
            url="https://epsg.org/guidance-notes.html",
        ),
    ),
    # --- Gdańskie Wody, PIG-PIB, the CAMELS family ----------------------------------
    TierBSpec(
        name="gdanskiewody_daily",
        function="obserwator._parsing.gdanskiewody.parse_gdanskiewody_month",
        definition="Daily sums and means of Gdańskie Wody's stations",
        convention=_convention(
            day="24 hours from 06:00 UTC of the day to 06:00 UTC of the next, the "
            "provider's own day",
            gaps="null is no value; a day without all 24 values has none",
            sums="precipitation is the sum of the 24 hours, the other quantities "
            "their mean, both to three decimals; wind direction has no daily value",
            order="none",
        ),
        source=_note("gdanskiewody", "Gdańskie Wody", "Quantities"),
        constants=(
            _constant(
                "hours_of_a_day",
                Fraction(24),
                "h",
                _note("gdanskiewody", "Gdańskie Wody", "Quantities"),
            ),
        ),
    ),
    TierBSpec(
        name="gdanskiewody_hours",
        function="obserwator._parsing.gdanskiewody.hourly_points",
        definition="Hourly values of Gdańskie Wody's stations",
        convention=_convention(
            day="the label is UTC and names the start of the hour",
            gaps="null is no value; the hour in progress is a partial value",
            sums="none: the hourly values are the provider's",
            order="none",
        ),
        source=_note("gdanskiewody", "Gdańskie Wody", "Quantities"),
    ),
    TierBSpec(
        name="pig_readings",
        function="obserwator._parsing.pig.parse_pig_readings",
        definition="Readings of PIG-PIB's groundwater points",
        convention=_convention(
            day="the date of DATA_POMIARU, a reading of 06:00 UTC",
            gaps="null is no value; a depth below 0 is a level above the ground",
            sums="the level above sea level is the point's elevation less the depth, "
            "to the centimetre",
            order="none",
        ),
        source=_note("pig", "PIG-PIB", "whole note"),
    ),
    TierBSpec(
        name="pig_automatic_hours",
        function="obserwator._parsing.pig.auto_hours",
        definition="Hourly levels of PIG-PIB's automatic points",
        convention=_convention(
            day="TIME is an instant whose Warsaw wall clock is the stored UTC hour; "
            "on the first day of summer time the hours 01 and 02 share a wall hour "
            "and are told apart by the service's own answer for hour 02",
            gaps="null is no value; an hour after the answer is left out; so is a "
            "pair of the summer-time day that cannot be told apart",
            sums="none",
            order="of two rows of an hour the later OBJECTID",
        ),
        source=_note("pig", "PIG-PIB", "The time of mwp_auto"),
    ),
    TierBSpec(
        name="pig_logger_hours",
        function="obserwator._parsing.pig.logger_hours",
        definition="Hourly water temperature of PIG-PIB's loggers",
        convention=_convention(
            day="as the automatic points; the stored day of the row must agree",
            gaps="999999999 is no value; pressures are left out",
            sums="none; degC as published",
            order="of two rows of an hour the later OBJECTID",
        ),
        source=_note("pig", "PIG-PIB", "The time of mwp_auto"),
        constants=(
            _constant(
                "missing_logger",
                999_999_999.0,
                "1",
                _note("pig", "PIG-PIB", "The time of mwp_auto"),
            ),
        ),
    ),
    TierBSpec(
        name="camels_daily",
        function="obserwator._parsing.camels.parse_camels_series",
        definition="Daily forcings and simulations of CAMELS-PL",
        convention=_convention(
            day="the date of the row; the hours of a day are those of the source of "
            "each forcing, which the release does not give",
            gaps="an empty cell is no value",
            sums="none; the units of the release",
            order="none",
        ),
        source=Source(
            citation="CAMELS-PL, data description",
            locator="time series",
            url="https://doi.org/10.5281/zenodo.23275336",
        ),
    ),
    TierBSpec(
        name="camels_cz_daily",
        function="obserwator._parsing.camels_cz.parse_camels_cz_series",
        definition="Daily forcings of CAMELS-CZ",
        convention=_convention(
            day="the date of the row; the release's NetCDF files name the time zone "
            "Europe/Paris, and nothing says when the day of ČHMÚ's data begins",
            gaps="an empty cell is no value",
            sums="none; the units of the release",
            order="none",
        ),
        source=Source(
            citation="CAMELS-CZ, Zenodo record 17769325",
            locator="timeseries",
            url="https://doi.org/10.5281/zenodo.17769325",
        ),
    ),
    # --- rules of the builds ---------------------------------------------------------
    TierBSpec(
        name="version_order",
        function="obserwator.store.series._pick_current",
        definition="The current version of a provider's file",
        convention=_convention(
            day="none",
            gaps="none",
            sums="none",
            order="the newest Last-Modified of the server (without one the time of "
            "the download), then the newest download, then the last path",
        ),
        source=_decision("ADR-017", "current version of an archive"),
    ),
    TierBSpec(
        name="publication_order",
        function="obserwator.store.series._by_precedence",
        definition="The version that gives a reading two publications hold",
        convention=_convention(
            day="none",
            gaps="none",
            sums="none",
            order="the publication downloaded last, then the last path; an older one "
            "gives only the readings the newer ones lack",
        ),
        source=_decision("ADR-035", "readings of PIG-PIB, rule W7"),
    ),
    TierBSpec(
        name="synop_order",
        function="obserwator.store.series._superseded",
        definition="The file that gives a synoptic station's year",
        convention=_convention(
            day="none",
            gaps="none",
            sums="none",
            order="the station's own archive of a year replaces the station's records "
            "of that year in the monthly files of the whole country",
        ),
        source=_decision("ADR-022", "daily series of the synoptic stations"),
    ),
    TierBSpec(
        name="tier_order",
        function="obserwator.store.subdaily._merge",
        definition="The input that gives an hour of a sub-daily series",
        convention=_convention(
            day="UTC hours, each by its start",
            gaps="a value beyond the physical bounds of its variable is none",
            sums="none",
            order="per station, variable and hour the first input with a value: "
            "verified before telemetry before operational",
        ),
        source=_decision("ADR-031", "order of the tiers"),
    ),
    TierBSpec(
        name="provider_errors",
        function="obserwator._provider_errors.provider_errors",
        definition="Values a provider published and that are known to be wrong",
        convention=_convention(
            day="none",
            gaps="a listed value of its station, variable and day is none, with the "
            "flag provider_error; the list compares the published number, so a value "
            "the provider corrects counts again",
            sums="none",
            order="none",
        ),
        source=_decision("ADR-059", "values known to be wrong"),
    ),
    TierBSpec(
        name="half_year_characteristics",
        function="obserwator.store.export._half_year_table",
        definition="Half-year and yearly characteristics computed of daily values",
        convention=_convention(
            day="winter from November 1 to April 30, summer from May 1 to October 31, "
            "of days as the daily series has them",
            gaps="a half-year with a day without a value has no values, the year "
            "without both half-years no mean",
            sums="the arithmetic mean of the daily values, the lowest and the highest "
            "daily value with the first and last day and the number of runs of days",
            order="none",
        ),
        source=_imgw("polr_format.txt", "dane_hydrologiczne/polroczne_i_roczne"),
    ),
    TierBSpec(
        name="hydrological_year",
        function="obserwator._parsing.common.hydro_to_calendar_date",
        definition="The hydrological year of a day",
        convention=_convention(
            day="year Y runs from November 1 of Y-1 to October 31 of Y; winter to "
            "April 30, summer from May 1",
            gaps="none",
            sums="none",
            order="none",
        ),
        source=Source(
            citation="Nogat, data contract",
            locator="DAT-3.4, hydrological_year.json",
            url="https://github.com/Daldek/Nogat",
        ),
    ),
)

DELEGATED: Final[tuple[Delegated, ...]] = (
    Delegated(
        name="PL-1992 (EPSG:2180) to WGS84 (EPSG:4326)",
        library="pyproj",
        versions=">=3.6",
        smoke_case="the central meridian at the equator, (500000, -5300000) m, is "
        "19 E, 0 N",
        test="tests/unit/test_cmp.py::test_transform_smoke",
    ),
    Delegated(
        name="Area of a polygon on the GRS80 ellipsoid",
        library="pyproj (GeographicLib)",
        versions=">=3.6",
        smoke_case="a 100 m square of PL-1992 on the central meridian is "
        "10000 / 0.9993^2 m2",
        test="tests/unit/test_cmp.py::test_geodesic_area_smoke",
    ),
    Delegated(
        name="Common borders of the map's outlines (coverage_clean) and their "
        "simplification (simplify)",
        library="shapely (GEOS)",
        versions=">=2.2",
        smoke_case="two squares that overlap by a tenth become two with a common "
        "border and the area of their union; a vertex nearer than the tolerance "
        "leaves a line",
        test="tests/unit/test_cmp.py::test_coverage_smoke",
    ),
)
