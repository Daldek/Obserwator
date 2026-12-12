"""Provider registry, ČHMÚ descriptors and per-station files (spec 2026-10-18 §2)."""

import re
from datetime import date

import pytest

from obserwator._provider_files import CODE_GRAMMAR
from obserwator.attribution import attribution
from obserwator.datasets import (
    CAPTURE_SCOPE,
    STATION_CODE_PATTERN,
    ArchiveFile,
    DatasetDescriptor,
    License,
    _archive_from_path,
    _capture_file,
    _station_file,
    _station_files,
    archive_files,
    datasets,
    get_dataset,
    get_provider,
    providers,
    station_source_files,
)
from obserwator.exceptions import ObserwatorValidationError
from obserwator.providers.pl.imgw import _indexed_file
from obserwator.store.content import CONTENT_FORMS

HYDRO = "cz.chmu.hydro_daily"
METEO = "cz.chmu.meteo_daily"
# Fictional codes: no published ČHMÚ code starts with 0-203-1-9 or 0-203-0-9.
A, B = "0-203-1-900001", "0-203-1-CB900003"
M = "0-203-0-90001"
GROUNDWATER_KEYS = [
    "cz.chmu.groundwater_daily",
    "cz.chmu.groundwater_weekly",
    "cz.chmu.groundwater_recent",
    "cz.chmu.groundwater_characteristic",
    "cz.chmu.groundwater_stations",
    "cz.chmu.groundwater_now",
]
CHMU_KEYS = [
    HYDRO,
    METEO,
    "cz.chmu.hydro_stations",
    "cz.chmu.meteo_stations",
    "cz.chmu.hydro_now",
    "cz.chmu.meteo_now",
    *GROUNDWATER_KEYS,
    # The operational day files, the live tail's now files, the climate now files of
    # current read (ADR-043) and the validated hourly set (ADR-030, O2), then the
    # hourly series built per month from them (ADR-031).
    "cz.chmu.hydro_recent",
    "cz.chmu.hydro_current",
    "cz.chmu.meteo_current",
    "cz.chmu.hydro_hourly",
    "cz.chmu.hydro_subdaily",
]


def test_providers_follow_the_registry_table():
    imgw, chmu, gdanskiewody, pig, camels, cmems, *_ = providers()
    # CAMELS-PL (ADR-036): Zenodo's releases; its gauges are IMGW-PIB's stations.
    assert (camels.id, camels.short_name, camels.country, camels.key_prefix) == (
        "CAMELS",
        "CAMELS-PL",
        "PL",
        "pl.camels",
    )
    assert camels.base_url == "https://zenodo.org/"
    assert camels.station_code_pattern == imgw.station_code_pattern
    assert camels.license.id == "CC-BY-4.0" and camels.adapter.joins == "IMGW"
    assert (imgw.id, imgw.short_name, imgw.country, imgw.key_prefix) == (
        "IMGW",
        "IMGW-PIB",
        "PL",
        "pl.imgw",
    )
    assert imgw.name == (
        "Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy"
    )
    assert imgw.base_url == (
        "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/"
    )
    assert imgw.license.id == "IMGW-PIB" and imgw.license.terms_url is None
    assert imgw.processed_attribution == attribution("imgw").attribution[1]
    assert imgw.station_code_pattern == "^[0-9]{9}$"
    assert (chmu.id, chmu.short_name, chmu.country, chmu.key_prefix) == (
        "CHMU",
        "ČHMÚ",
        "CZ",
        "cz.chmu",
    )
    assert chmu.name == "Český hydrometeorologický ústav"
    assert chmu.base_url == "https://opendata.chmi.cz/"
    chmu_source, chmu_processed = attribution("chmu").attribution
    assert chmu.license == License(
        "CC-BY-4.0",
        chmu_source,
        "https://creativecommons.org/licenses/by/4.0/",
        "https://www.chmi.cz/vylou%C4%8Den%C3%AD-odpov%C4%9Bdnosti",
    )
    assert chmu.processed_attribution == chmu_processed
    assert chmu.notice == (
        "The CC BY 4.0 licence permits copying, changes and commercial use provided "
        "that the author ČHMÚ is credited, the licence is given and the changes are "
        "marked."
    )
    assert chmu.notice.localized("pl") == (
        "Licencja CC BY 4.0 dopuszcza kopiowanie, zmiany i użycie komercyjne pod "
        "warunkiem uznania autorstwa ČHMÚ, podania licencji i oznaczenia zmian."
    )
    assert chmu.station_code_pattern == "^0-[0-9]{1,5}-[0-9]{1,5}-[0-9A-Z]{1,16}$"
    assert chmu.datasets == tuple(CHMU_KEYS)
    assert imgw.datasets == tuple(
        item.key for item in datasets() if item.key.startswith("pl.imgw.")
    )
    # ADR-034: Gdańskie Wody, the first provider that is no national service, last.
    assert (gdanskiewody.id, gdanskiewody.country, gdanskiewody.key_prefix) == (
        "GDANSKIEWODY",
        "PL",
        "pl.gdanskiewody",
    )
    assert gdanskiewody.credential is not None
    assert gdanskiewody.station_code_pattern == "^GDANSKIEWODY-[1-9][0-9]{0,2}$"
    assert (pig.id, pig.short_name, pig.country, pig.key_prefix) == (
        "PIG",
        "PIG-PIB",
        "PL",
        "pl.pig",
    )
    assert pig.credential is None
    assert pig.station_code_pattern == "^[1-9][0-9]{0,5}$"
    # ADR-047: Copernicus Marine, a sea product of no country, last; not served by
    # default, its platforms the stations ``CMEMS-<platform_code>``.
    assert (cmems.id, cmems.short_name, cmems.country, cmems.key_prefix) == (
        "CMEMS",
        "Copernicus Marine",
        "XX",
        "xx.cmems",
    )
    assert cmems.base_url == "https://s3.waw3-1.cloudferro.com/mdl-native-08/native/"
    assert cmems.credential is None and not cmems.adapter.served_by_default
    assert cmems.license.id == "Copernicus-Marine-Service"
    assert cmems.station_code_pattern == "^CMEMS-[A-Za-z0-9][A-Za-z0-9-]{0,31}$"
    assert cmems.datasets == (
        "xx.cmems.platforms",
        "xx.cmems.latest",
        "xx.cmems.monthly",
        "xx.cmems.history",
        "xx.cmems.tide_gauge_hourly",
        "xx.cmems.mooring_hourly",
        "xx.cmems.mooring_profiles",
        "xx.cmems.adcp_profiles",
    )


def test_license_notice_is_the_attribution_then_the_notice_in_the_language_asked():
    chmu, imgw = get_provider("CHMU"), get_provider("IMGW")
    source, processed_line = attribution("chmu").attribution

    notice = chmu.license_notice()
    processed = chmu.license_notice(attribution("chmu"))

    assert notice == f"{source}. {chmu.notice}"
    assert processed == f"{source}. {processed_line}. {chmu.notice}"
    # The attribution keeps its wording; only the provider's notice is translated.
    assert notice.localized("pl") == (
        f"{source}. Licencja CC BY 4.0 dopuszcza kopiowanie, zmiany "
        "i użycie komercyjne pod warunkiem uznania autorstwa ČHMÚ, podania licencji i "
        "oznaczenia zmian."
    )
    # IMGW-PIB data: the lines, then the links to the terms, never a summary of
    # them (Nogat DEV-20.7, ECO-065), in either language.
    lines = attribution("imgw")
    terms = " ".join(lines.terms_notice)
    imgw_notice = imgw.license_notice(lines)
    expected = f"{'. '.join(lines.attribution)}. {terms}"
    assert imgw_notice.localized("pl") == str(imgw_notice) == expected


def test_provider_lookup_by_id_or_key_prefix():
    assert get_provider("cz.chmu") is get_provider("CHMU")
    assert get_provider("pl.imgw") is get_provider("IMGW")
    assert get_provider("xx.cmems") is get_provider("CMEMS")
    for unknown in ("ČHMÚ", "chmu", "si.arso", None):
        with pytest.raises(ObserwatorValidationError) as error:
            get_provider(unknown)
        assert error.value.details["option"] == "provider"
        assert error.value.details["allowed"] == [
            "IMGW",
            "CHMU",
            "GDANSKIEWODY",
            "PIG",
            "CAMELS",
            "CMEMS",
            "SMHI",
            "SYKE",
            "FMI",
            "DMI",
            "SHMU",
            "SGU",
            "KNMI",
            "METEOFRANCE",
            "METEOLUX",
        ]


def test_registry_invariants_across_providers():
    registry = datasets()
    names = [
        name
        for item in registry
        for name in (item.key, item.slug, item.legacy_alias)
        if name is not None
    ]
    assert len(names) == len(set(names))
    by_provider = {provider.id: provider for provider in providers()}
    for item in registry:
        provider = by_provider[item.provider]
        assert item.key.startswith(provider.key_prefix + ".")
        # PMAXTP has the terms of its project page (ADR-012 D8), hydro.imgw.pl's
        # station details (hydrological and meteorological), its maps and the
        # answers of its station endpoints those of that service (ADR-021, ADR-030).
        expected = provider.license
        if item.key == "pl.imgw.pmaxtp":
            expected = License(
                "IMGW-PIB",
                attribution("pmaxtp", processed=False).attribution[0],
                "https://klimat.imgw.pl/opady-maksymalne",
            )
        if item.key in (
            "pl.imgw.hydro_details",
            "pl.imgw.meteo_details",
            "pl.imgw.hydro_states_current",
            "pl.imgw.hydro_operational",
            "pl.imgw.meteo_operational",
            "pl.imgw.meteo_states_current",
        ):
            expected = License(
                "IMGW-PIB",
                attribution("imgw_hydro", processed=False).attribution[0],
                "https://hydro.imgw.pl/#/regulamin",
            )
        # CAMELS-PL's catchment series derived from E-OBS follow the E-OBS data
        # policy; the release's ZIP, CC BY 4.0, names that policy for its E-OBS part
        # (ADR-036, Nogat ECO-088).
        policy = "https://www.ecad.eu/documents/ECAD_datapolicy.pdf"
        if item.key in ("pl.camels.forcing_eobs_daily", "pl.camels.simulations_daily"):
            expected = License(
                "E-OBS-data-policy", provider.license.attribution, policy
            )
        if item.key == "pl.camels.release":
            license_ = provider.license
            expected = License(license_.id, license_.attribution, license_.url, policy)
        assert item.license == expected
        assert item.key in provider.datasets
    assert [key for provider in providers() for key in provider.datasets] == [
        item.key for item in registry
    ]
    roots = {
        provider: {
            item.server_dir.split("/")[0]
            for item in registry
            if item.provider == provider and item.server_dir is not None
        }
        for provider in by_provider
    }
    # The current-data API of IMGW-PIB lies below its site, not below the archive,
    # hydro.imgw.pl's station pages and map of water states below its backend
    # (ADR-021, ADR-030), the warning archives below the published files (ADR-023)
    # and the monthly telemetry below the datastore (ADR-030).
    assert roots == {
        "IMGW": {
            "dane_hydrologiczne",
            "dane_meteorologiczne",
            "dane_aktynometryczne",
            "api",
            "station",
            "map",
            "arch",
            "Arch",
        },
        "CHMU": {"hydrology", "meteorology"},
        "GDANSKIEWODY": {"rest"},
        "PIG": {"mwp", "mwp_auto"},
        "CAMELS": {"api"},
        # ADR-047: the product's directory on CloudFerro's S3.
        "CMEMS": {"INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032"},
        # ADR-048: one host per SMHI API.
        "SMHI": {
            "opendata-download-hydroobs.smhi.se",
            "opendata-download-metobs.smhi.se",
        },
        # ADR-048: the API's host, as SMHI's.
        "SYKE": {"rajapinnat.ymparisto.fi"},
        # ADR-048: the WFS's host, as SMHI's and Syke's.
        "FMI": {"opendata.fmi.fi"},
        # ADR-050: the API's host, as FMI's.
        "DMI": {"opendataapi.dmi.dk"},
        # ADR-050: the hosts of its open data server and of its ArcGIS server.
        "SHMU": {"opendata.shmu.sk", "arcgis.shmu.sk"},
        # ADR-050: the API's host, as DMI's.
        "SGU": {"api.sgu.se"},
        # ADR-052: the hosts of its pages, its scripted route and its CDN.
        "KNMI": {"www.knmi.nl", "www.daggegevens.knmi.nl", "cdn.knmi.nl"},
        # ADR-052: the host of the S3 bucket, as KNMI's CDN.
        "METEOFRANCE": {"meteofrance.s3.sbg.io.cloud.ovh.net"},
        # ADR-052: the API's host and data.public.lu's host of the uploads.
        "METEOLUX": {"metapi.ana.lu", "download.data.public.lu"},
    }
    imgw, chmu = (
        re.compile(get_provider(p).station_code_pattern) for p in ("IMGW", "CHMU")
    )
    union = re.compile(STATION_CODE_PATTERN)
    for code in ("149190310", A, B, M, "0-20000-0-11406", "0-203-0-42106052001"):
        assert bool(imgw.fullmatch(code)) != bool(chmu.fullmatch(code)), code
        assert union.fullmatch(code)
    for code in ("12345678", "0-203-1-cb900003", "0-203-1-", "149190310 "):
        assert not union.fullmatch(code)
        assert not imgw.fullmatch(code) and not chmu.fullmatch(code)
    # Every provider's grammar, PIG-PIB's included, and the file-fed form
    # <ID>-<code> (ADR-033) are disjoint: a code names one provider only.  A
    # built-in code of the form <ID>-<code> carries its own provider's ID. A provider
    # whose catalog describes another's stations (CAMELS-PL, ADR-036) shares the
    # grammar of that provider, whose codes name its stations.
    samples = {
        "IMGW": ("149190310", "123456789"),
        "CHMU": (A, B, M, "0-203-1-001000", "0-20000-0-11406"),
        "GDANSKIEWODY": ("GDANSKIEWODY-1", "GDANSKIEWODY-999"),
        "PIG": ("1", "6495", "999999"),
    }
    file_fed = re.compile(CODE_GRAMMAR)
    grammars = {
        p.id: re.compile(p.station_code_pattern)
        for p in providers()
        if p.adapter.joins is None
    }
    for joined in (p for p in providers() if p.adapter.joins is not None):
        host = get_provider(joined.adapter.joins)
        assert joined.station_code_pattern == host.station_code_pattern
    assert set(samples) <= set(grammars)
    for owner, codes in samples.items():
        for code in codes:
            assert union.fullmatch(code), code
            assert {p for p, g in grammars.items() if g.fullmatch(code)} == {owner}
            assert not file_fed.fullmatch(code) or code.startswith(f"{owner}-")
    for code in ("RZGW-12", "MOJE-stacja_1"):
        assert file_fed.fullmatch(code) and union.fullmatch(code)
        assert not any(g.fullmatch(code) for g in grammars.values()), code
    for code in ("0", "1234567", "012345"):
        assert not any(g.fullmatch(code) for g in grammars.values()), code


def test_content_forms_only_for_the_chmu_json_datasets():
    for item in datasets():
        assert item.content_form is None or item.content_form in CONTENT_FORMS
        expected = (
            CONTENT_FORMS[item.content_form].volatile_fields
            if item.content_form
            else ()
        )
        assert item.volatile_fields == expected
    assert [item.key for item in datasets() if item.content_form] == [
        HYDRO,
        "cz.chmu.hydro_stations",
        "cz.chmu.meteo_stations",
        "cz.chmu.hydro_now",
        "cz.chmu.meteo_now",
        "cz.chmu.groundwater_stations",
        "cz.chmu.groundwater_now",
        "cz.chmu.hydro_hourly",
        "pl.pig.groundwater_stations",
        "pl.pig.groundwater_readings",
        "pl.pig.groundwater_chemistry",
        "pl.pig.groundwater_watchlist",
        # ADR-048: SMHI's station lists without each station's updated (smhi-json/1).
        "se.smhi.meteo_stations",
        "se.smhi.hydro_stations",
        # ADR-048: the rows of Syke's tables (syke-json/1).
        "fi.syke.sites",
        # ADR-050: DMI's answers without the time they were made (dmi-json/1).
        "dk.dmi.meteo_stations",
        "dk.dmi.ocean_stations",
        "dk.dmi.meteo_archive",
        "dk.dmi.ocean_archive",
        # ADR-050: SGU's answers without the time they were made (sgu-json/1).
        "se.sgu.groundwater_stations",
        "se.sgu.groundwater_levels",
        # ADR-052: KNMI's ZIPs by their members' texts (knmi-zip/1).
        "nl.knmi.daily_archive",
        "nl.knmi.hourly_archive",
        # ADR-052: Météo-France's gzip files by their unpacked text (meteofrance-gzip/1).
        "fr.meteofrance.daily_archive",
        "fr.meteofrance.hourly_archive",
        "fr.meteofrance.six_minute_archive",
    ]


def test_chmu_descriptors_follow_the_spec_table():
    assert [item.key for item in datasets(provider="CHMU")] == CHMU_KEYS
    assert [item.key for item in datasets(provider="cz.chmu", kind="meteo")] == [
        METEO,
        "cz.chmu.meteo_stations",
        "cz.chmu.meteo_now",
        "cz.chmu.meteo_current",
    ]
    hydro, meteo, hydro_list, meteo_list, hydro_now, meteo_now = datasets(
        provider="CHMU"
    )[:6]
    assert (hydro.slug, hydro.server_dir, hydro.parser) == (
        "chmu_hydro_daily",
        "hydrology/historical/data/daily",
        "parse_chmu_hydro_daily",
    )
    assert hydro.variables == {"H": "cm", "Q": "m3/s", "T": "degC"}
    assert set(hydro.variable_notes) == set(hydro.variables)
    assert (hydro.time_unit, hydro.year_type, hydro.first_year) == (
        "day",
        "calendar",
        1887,
    )
    assert (hydro.archive_scope, hydro.update_signal, hydro.measurement_fields) == (
        "station_year",
        "listing",
        (),
    )
    assert (meteo.slug, meteo.server_dir, meteo.parser) == (
        "chmu_meteo_daily",
        "meteorology/climate/historical_csv/data/daily",
        "parse_chmu_meteo_daily",
    )
    assert meteo.variables == {
        "P": "mm",
        "Tmean": "degC",
        "Tmax": "degC",
        "Tmin": "degC",
        "snow_cover": "cm",
        "fresh_snow": "cm",
    }
    assert set(meteo.variable_notes) == set(meteo.variables)
    assert (meteo.first_year, meteo.archive_scope, meteo.update_signal) == (
        None,
        "station_element",
        "listing",
    )
    assert meteo.measurement_fields == ("quality", "source_flag")
    for item, directory in (
        (hydro_list, "hydrology/historical/metadata"),
        (meteo_list, "meteorology/climate/historical/metadata"),
    ):
        assert (item.server_dir, item.parser, item.time_unit) == (
            directory,
            "parse_chmu_stations",
            "station_list",
        )
        assert (item.archive_scope, item.update_signal, item.in_store) == (
            "country",
            "http",
            True,
        )
    # The station metadata of the catalog (ADR-015): ``now`` files kept verbatim,
    # the hydro ones without a stable signal, the daily meteo file by its listing.
    for item, directory, signal in (
        (hydro_now, "hydrology/now/metadata", "none"),
        (meteo_now, "meteorology/climate/now/metadata", "listing"),
    ):
        assert (item.server_dir, item.parser, item.time_unit) == (
            directory,
            None,
            "station_list",
        )
        assert (item.update_signal, item.in_store, item.kept_fields) == (
            signal,
            True,
            (),
        )
    # ČHMÚ's groundwater (ADR-032): two series of one directory, the operational
    # months and the statistics without a series, the two lists of the objects.
    assert [item.key for item in datasets(provider="CHMU", kind="groundwater")] == (
        GROUNDWATER_KEYS
    )
    daily, weekly, recent, characteristic, objects, current = datasets(
        provider="CHMU", kind="groundwater"
    )
    for item, unit, first in ((daily, "day", 1960), (weekly, "week", 1933)):
        assert (item.server_dir, item.parser, item.archive_scope) == (
            "hydrology/groundwater/historical/data",
            "parse_chmu_groundwater",
            "station_year",
        )
        assert item.variables == {"H_asl": "m", "spring_yield": "l/s", "T": "degC"}
        assert set(item.variable_notes) == set(item.variables)
        assert (item.time_unit, item.first_year, item.tier) == (unit, first, "verified")
    assert (recent.server_dir, recent.parser, recent.archive_scope) == (
        "hydrology/groundwater/recent/data",
        None,
        "station_month",
    )
    assert (recent.time_unit, recent.first_year, recent.tier) == (
        "day",
        2025,
        "operational",
    )
    assert recent.variables == {"H_asl": "m", "spring_yield": "l/s"}
    assert (
        characteristic.server_dir,
        characteristic.archive_scope,
        characteristic.time_unit,
        characteristic.year_type,
    ) == ("hydrology/groundwater/characteristic/data", "station", "statistics", "none")
    for item, directory, signal in (
        (objects, "hydrology/groundwater/historical/metadata", "http"),
        (current, "hydrology/groundwater/now/metadata", "none"),
    ):
        assert (item.server_dir, item.time_unit, item.archive_scope) == (
            directory,
            "station_list",
            "country",
        )
        assert (item.update_signal, item.content_form) == (signal, "chmu-json/1")
    assert {item.update_signal for item in (daily, weekly, recent, characteristic)} == {
        "listing"
    }
    with pytest.raises(ObserwatorValidationError) as error:
        datasets(provider="ARSO")
    assert error.value.details["option"] == "provider"


def test_hydro_files_are_station_year_candidates_in_code_order():
    files = archive_files(HYDRO, stations=[B, A, A], years="2023-2024")
    assert [(item.station_code, item.year) for item in files] == [
        (A, 2023),
        (A, 2024),
        (B, 2023),
        (B, 2024),
    ]
    first = files[0]
    assert first == ArchiveFile(
        HYDRO,
        f"hydrology/historical/data/daily/H_{A}_DQ_2023.json",
        f"https://opendata.chmi.cz/hydrology/historical/data/daily/H_{A}_DQ_2023.json",
        2023,
        None,
        None,
        "calendar",
        date(2023, 1, 1),
        date(2023, 12, 31),
        A,
    )
    assert archive_files("chmu_hydro_daily", stations=[A], years=1887)[0].year == 1887


def test_meteo_files_are_six_elements_per_station():
    foreign = "0-20000-0-99903"
    files = archive_files(METEO, stations=[M, foreign])
    # Stations in code order ("0-20000-…" < "0-203-…"), elements SRA, T, TMA, TMI,
    # SCE, SNO.
    elements = ("SRA", "T", "TMA", "TMI", "SCE", "SNO")
    assert [(item.station_code, item.param) for item in files] == [
        *((foreign, element) for element in elements),
        *((M, element) for element in elements),
    ]
    base = "meteorology/climate/historical_csv/data/daily"
    assert [item.server_path for item in files[6:]] == [
        f"{base}/precipitation/dly-{M}-SRA.csv",
        f"{base}/temperature/dly-{M}-T.csv",
        f"{base}/temperature/dly-{M}-TMA.csv",
        f"{base}/temperature/dly-{M}-TMI.csv",
        f"{base}/snow/dly-{M}-SCE.csv",
        f"{base}/snow/dly-{M}-SNO.csv",
    ]
    assert all(
        (item.year, item.month, item.year_type, item.period_start, item.period_end)
        == (None, None, "none", None, None)
        for item in files
    )
    assert (
        files[6].url == f"https://opendata.chmi.cz/{base}/precipitation/dly-{M}-SRA.csv"
    )


@pytest.mark.parametrize(
    ("dataset", "options", "option"),
    [
        (HYDRO, {"years": 2024}, "stations"),
        (HYDRO, {"stations": [A]}, "years"),
        (HYDRO, {"stations": [A], "years": 2024, "months": [1]}, "months"),
        (HYDRO, {"stations": [A], "years": 2024, "params": ["H"]}, "params"),
        (HYDRO, {"stations": [A], "years": 1886}, "years"),
        (HYDRO, {"stations": ["149190310"], "years": 2024}, "stations"),
        (HYDRO, {"stations": [], "years": 2024}, "stations"),
        (HYDRO, {"stations": A, "years": 2024}, "stations"),
        (HYDRO, {"stations": ["0-203-1-cb900003"], "years": 2024}, "stations"),
        (METEO, {}, "stations"),
        (METEO, {"stations": [M], "years": 2024}, "years"),
        (METEO, {"stations": [M], "months": 1}, "months"),
        ("pl.imgw.hydro_daily", {"years": 2024, "stations": [A]}, "stations"),
        ("pl.imgw.hydro_daily", {}, "years"),
        ("cz.chmu.hydro_stations", {"stations": [A]}, "dataset"),
    ],
)
def test_file_options_follow_the_provider_rules(dataset, options, option):
    with pytest.raises(ObserwatorValidationError) as error:
        archive_files(dataset, **options)
    assert error.value.details["option"] == option
    if options.get("years") == 1886:
        assert error.value.details["minimum"] == 1887


def test_station_code_errors_name_the_rejected_codes():
    with pytest.raises(ObserwatorValidationError) as error:
        archive_files(HYDRO, stations=[A, "149190310", "0-203-1-x"], years=2024)
    assert error.value.details["value"] == ["149190310", "0-203-1-x"]


def test_station_lists_of_each_provider():
    hydro, meteo = station_source_files(provider="CHMU")
    assert (hydro.dataset, hydro.server_path) == (
        "cz.chmu.hydro_stations",
        "hydrology/historical/metadata/meta1.json",
    )
    assert (meteo.dataset, meteo.url) == (
        "cz.chmu.meteo_stations",
        "https://opendata.chmi.cz/meteorology/climate/historical/metadata/meta1.json",
    )
    assert (hydro.year, hydro.year_type, hydro.station_code) == (None, "none", None)
    assert station_source_files() == station_source_files(provider="pl.imgw")
    with pytest.raises(ObserwatorValidationError):
        station_source_files(provider="ARSO")


def _named_by_listing(item: DatasetDescriptor) -> bool:
    """Whether `archive_files` refuses a dataset as named by a server's listing."""
    try:
        archive_files(item.key)
    except ObserwatorValidationError as error:
        return error.details.get("reason") == "listing"
    return False


def _every_file() -> list[ArchiveFile]:
    files: list[ArchiveFile] = []
    for item in datasets():
        if item.time_unit == "station_list":
            files += _station_files(item.key)
            if item.key == "cz.chmu.meteo_now":
                daily = _station_file(item, "meta1-20261018.json")
                assert daily is not None
                files.append(daily)
        elif item.server_dir is None:
            continue
        elif item.archive_scope == "station_element_month":
            # Named by the station list a raw root holds (ADR-034), never by
            # archive_files: test_provider_gdanskiewody maps them back.
            continue
        elif item.provider == "SYKE":
            # A site's year, named by the stored tables of the sites (ADR-048).
            path = f"{item.server_dir}/6702520/3314/2005.json.gz"
            year = get_provider("SYKE").adapter.archive_from_path(item, path)
            assert year is not None
            files.append(year)
        elif _named_by_listing(item):
            # Copernicus Marine's collections are named by S3's listing of their
            # directories (ADR-047): test_provider_cmems maps their paths back.
            continue
        elif item.time_unit == "snapshot" and item.archive_scope == "country":
            # One file holding the whole table.
            files += archive_files(item.key)
        elif item.archive_scope == CAPTURE_SCOPE:
            # A sealed capture of a UTC day, also the first day of a year and a leap day.
            days = (date(2026, 11, 22), date(2027, 1, 1), date(2028, 2, 29))
            files += [_capture_file(item, day) for day in days]
        elif get_provider(item.provider).adapter.indexed(item):
            # Files named in the folder index: one in a range folder, the summary.
            files += [
                _indexed_file(item, "Kłodzko/Źródłowe/1991-1992/Klodzko1991-1992.xls"),
                _indexed_file(item, "Promieniowanie słoneczne_zakres danych.xlsx"),
            ]
        elif item.provider == "FMI":
            # A station's year, named by the stored station list (ADR-048).
            path = f"{item.server_dir}/100971/1829.xml.gz"
            year = get_provider("FMI").adapter.archive_from_path(item, path)
            assert year is not None
            files.append(year)
        elif item.provider == "DMI":
            # A station's year of one parameter, named by the stored list (ADR-050).
            parameter = "temp_dry" if item.kind == "meteo" else "sealev_dvr"
            path = f"{item.server_dir}/06180/2025/{parameter}.json.gz"
            year = get_provider("DMI").adapter.archive_from_path(item, path)
            assert year is not None
            files.append(year)
        elif item.provider == "SGU":
            # A well's whole record, named by the stored list (ADR-050).
            for well in ("13_2", "EFD-314-K"):
                path = f"{item.server_dir}/{well}.json.gz"
                record = get_provider("SGU").adapter.archive_from_path(item, path)
                assert record is not None
                files.append(record)
        elif item.provider == "KNMI":
            # A station's file, named by the page of the data's links (ADR-052).
            name = (
                "etmgeg_260.zip"
                if item.time_unit == "day"
                else "uurgeg_260_2021-2030.zip"
            )
            record = get_provider("KNMI").adapter.archive_from_path(
                item, f"{item.server_dir}/{name}"
            )
            assert record is not None
            files.append(record)
        elif item.provider == "METEOLUX":
            # The one file of Findel's whole record (ADR-052).
            files += archive_files(item.key)
        elif item.archive_scope == "station_year" and item.provider == "IMGW":
            # A station's file per folder, and the monthly files from 2001.
            years = [item.first_year or 1966, 1995, 2000, 2001, 2024]
            files += archive_files(
                item.key, stations=["353140200"], years=years, months=[1]
            )
        elif item.archive_scope == "station_year":
            first = item.first_year or 1887
            files += archive_files(item.key, stations=[A, B], years=[first, 2025])
        elif item.archive_scope == "station_month":
            files += archive_files(item.key, stations=[A, B], years=[2025, 2026])
        elif item.provider == "SMHI":
            # SMHI's codes name the API (ADR-048): metobs M, hydroobs H.
            letter = "M" if item.kind == "meteo" else "H"
            files += archive_files(item.key, stations=[f"SMHI-{letter}98230"])
        elif item.archive_scope in ("station_element", "station"):
            files += archive_files(item.key, stations=[M, "0-20000-0-11406"])
        elif item.time_unit == "release":
            # The newest supported release's ZIP and that of each one named (ADR-036).
            adapter = get_provider(item.provider).adapter
            files += archive_files(item.key)
            files += [
                file
                for version in ("2.0.0", "2.1.0")
                for file in adapter.archive_release(item, version)
            ]
        else:
            first = item.first_year or 1951
            years = [year for year in (1995, 2000, 2001, 2024) if year > first]
            files += archive_files(item.key, years=[first, *years])
    return files


def test_reverse_mapping_recreates_every_file():
    files = _every_file()
    assert {file.dataset for file in files} == {
        item.key
        for item in datasets()
        if item.server_dir is not None
        and item.archive_scope != "station_element_month"
        and not _named_by_listing(item)
    }
    for file in files:
        assert _archive_from_path(file.dataset, file.server_path) == file


@pytest.mark.parametrize(
    ("dataset", "server_path"),
    [
        (HYDRO, f"hydrology/historical/data/daily/H_{A}_DQ_2023_2024.json"),
        (HYDRO, f"hydrology/historical/data/daily/H_{A}_DQ_1886.json"),
        (HYDRO, f"hydrology/historical/data/daily/sub/H_{A}_DQ_2023.json"),
        (HYDRO, "hydrology/historical/data/daily/H_0-203-1-cb1_DQ_2023.json"),
        (
            METEO,
            f"meteorology/climate/historical_csv/data/daily/precipitation/dly-{M}-API30.csv",
        ),
        (
            METEO,
            f"meteorology/climate/historical_csv/data/daily/temperature/dly-{M}-TMInoc.csv",
        ),
        (
            METEO,
            f"meteorology/climate/historical_csv/data/daily/temperature/dly-{M}-SRA.csv",
        ),
        ("cz.chmu.hydro_stations", "hydrology/historical/metadata/meta2.json"),
        ("cz.chmu.hydro_now", "hydrology/now/metadata/meta2.json"),
        ("cz.chmu.meteo_now", "meteorology/climate/now/metadata/meta2-20261018.json"),
        ("cz.chmu.meteo_now", "meteorology/climate/now/metadata/meta1-2026101.json"),
        (
            "cz.chmu.groundwater_daily",
            f"hydrology/groundwater/historical/data/H_{A}_W_2012.json",
        ),
        (
            "cz.chmu.groundwater_weekly",
            f"hydrology/groundwater/historical/data/H_{A}_D_2012.json",
        ),
        (
            "cz.chmu.groundwater_weekly",
            f"hydrology/groundwater/historical/data/H_{A}_W_1932.json",
        ),
        (
            "cz.chmu.groundwater_recent",
            f"hydrology/groundwater/recent/data/{A}_D_2026.json",
        ),
        (
            "cz.chmu.groundwater_recent",
            f"hydrology/groundwater/recent/data/{A}_D_202613.json",
        ),
        (
            "cz.chmu.groundwater_characteristic",
            "hydrology/groundwater/characteristic/data/GCHAR_SCHEMA.json",
        ),
        ("pl.imgw.hydro_now", "api/data/synop"),
        ("pl.imgw.meteo_now", "api/data/hydro"),
        ("pl.imgw.hydro_daily", "dane_hydrologiczne/dobowe/2023/zjaw_2023.zip"),
        ("pl.imgw.hydro_daily", "dane_hydrologiczne/dobowe/2023/codz_2023_01.zip"),
        (
            "pl.imgw.meteo_climate_daily",
            "dane_meteorologiczne/dobowe/klimat/1950_1955/1950_k.zip",
        ),
    ],
)
def test_reverse_mapping_rejects_other_names(dataset, server_path):
    assert _archive_from_path(dataset, server_path) is None


def test_new_fields_have_defaults_so_3_0_constructors_still_work():
    license_ = License("IMGW-PIB", "Źródło", "https://example.invalid")
    archive = ArchiveFile(
        "pl.imgw.hydro_daily",
        "a/b.zip",
        "https://x/a/b.zip",
        2024,
        None,
        None,
        "hydrological",
        None,
        None,
    )
    descriptor = DatasetDescriptor(
        "pl.imgw.x",
        "x",
        "hydro",
        "X",
        "x",
        None,
        {},
        "day",
        "calendar",
        None,
        "http",
        license_,
        None,
        False,
    )
    assert (license_.terms_url, archive.station_code) == (None, None)
    assert (descriptor.provider, descriptor.archive_scope) == ("IMGW", "country")
    assert (descriptor.variable_notes, descriptor.measurement_fields) == ({}, ())
    assert (descriptor.content_form, descriptor.volatile_fields) == (None, ())
    assert get_dataset("chmu_meteo_daily").key == METEO
