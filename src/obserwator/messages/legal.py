"""
Names and formulas that keep their wording in every language.

The attribution lines and the terms lines are the only source of the texts the data
providers require (ADR-012, Nogat DEV §20): they are persisted in sidecars, series,
catalogs, PMAXTP cells and exports and printed on every surface with provider data,
and their wordings are prescribed (the IMGW-PIB terms, the PMAXTP terms, CC BY 4.0
of ČHMÚ and of ČÚZK, GUGiK's conditions of reuse), so a file must not depend on the
language of the person or program that wrote it; an institution has one official name.
The Polish text is the English one by design (the guard test allows it for this area
only).
"""

from obserwator.messages import Text

_IMGW_NAME = "Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy"
_IMGW_PROCESSED = (
    "Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu "
    "Badawczego zostały przetworzone"
)
_PMAXTP_PAGE = "https://klimat.imgw.pl/opady-maksymalne"
_PMAXTP_PROCESSED = (
    "Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu "
    f"Badawczego pochodzące ze strony {_PMAXTP_PAGE} zostały przetworzone"
)
_PMAXTP_MONOGRAPH = (
    "„Modele probabilistyczne opadów maksymalnych o określonym czasie trwania i "
    "prawdopodobieństwie przewyższenia – Projekt PMAXTP”, red. Bogdan Ozga-Zieliński, "
    f"{_IMGW_NAME}, Warszawa 2022"
)
_CHMU_ATTRIBUTION = (
    "Źródło danych: Český hydrometeorologický ústav (ČHMÚ), https://opendata.chmi.cz, "
    "licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
# CP never names the processing (ECO-071); `obserwator.attribution` reads an older
# „Dane ČHMÚ zostały przetworzone (…)” as this line.
_CHMU_PROCESSED = "Dane ČHMÚ zostały przetworzone"
_GUGIK_ATTRIBUTION = (
    "Źródło: Główny Urząd Geodezji i Kartografii – GUGiK, {products} (wytworzono "
    "{period}, pozyskano {date}); dane przetworzone"
)
_CUZK_ATTRIBUTION = (
    "Źródło: Český úřad zeměměřický a katastrální (ČÚZK), {products} (pozyskano "
    "{date}), licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); "
    "dane przetworzone"
)
_TERMS_DANEPUBLICZNE = (
    "Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations"
)
_TERMS_HYDRO = (
    "Regulamin serwisu hydrologicznego IMGW-PIB: https://hydro.imgw.pl/#/regulamin"
)
_TERMS_PMAXTP = f"Regulamin danych PMAXTP: {_PMAXTP_PAGE}"
# Gdańskie Wody's lines are drafts (ADR-034): its regulamin is shown only to a
# signed-in user, so neither the wording it requires nor its terms are known (ADR-034
# D9). `obserwator.attribution.provisional` marks them, and
# no server serves the data they come with until the provider's terms replace them.
_GDANSKIEWODY_SHORT = "Gdańskie Wody"
_GDANSKIEWODY_NAME = f"{_GDANSKIEWODY_SHORT} Sp. z o.o."
_GDANSKIEWODY_ATTRIBUTION = (
    f"Źródło danych: {_GDANSKIEWODY_NAME}, https://pomiary.gdanskiewody.pl "
    "(brzmienie robocze do czasu poznania regulaminu dostawcy)"
)
_GDANSKIEWODY_PROCESSED = "Dane Gdańskich Wód zostały przetworzone"
_TERMS_GDANSKIEWODY = (
    "Regulamin pomiary.gdanskiewody.pl: nieznany, widoczny tylko po zalogowaniu "
    "(https://pomiary.gdanskiewody.pl/login)"
)
# PIG-PIB (ADR-035): W, WP and the terms line RW of Nogat DEV-20.13, quoted from the
# table of provider lines; `obserwator.attribution` fills W's ``period`` (the years of
# the readings or hours of a product) and ``date`` (the days of the captures it read).
_PIG_SHORT = "PIG-PIB"
_PIG_NAME = "Państwowy Instytut Geologiczny – Państwowy Instytut Badawczy"
_PIG_ATTRIBUTION = (
    f"Źródło danych: {_PIG_NAME} ({_PIG_SHORT}), Monitoring Wód Podziemnych państwowej "
    "służby geologicznej (wytworzono {period}, pozyskano {date}), licencja CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/)"
)
_PIG_PROCESSED = "Dane PIG-PIB zostały przetworzone"
_TERMS_PIG = (
    "Regulamin danych PIG-PIB: "
    "https://www.pgi.gov.pl/rejestry-i-bazy-danych-geologicznych/zasady-korzystania-z-isp.html"
)
# CAMELS-PL (ADR-036, Nogat DEV-20.12, ECO-086, ECO-088, ECO-100): L is the citation the
# data description of the release asks for, its authors, year, title, version and DOI
# filled per product by `obserwator.attribution` from `obserwator._camels.RELEASES`; LK,
# its short form on the strip of a GUI view only; LP once processed; E, the
# acknowledgement the E-OBS data policy prescribes, in its English words; D, the
# citation of G2DC-PL+ (CC0 1.0); RE, the link to the E-OBS data policy.
_CAMELS_SHORT = "CAMELS-PL"
CAMELS_TITLE = (
    "CAMELS-PL: hydro-meteorological time series and landscape attributes for 869 "
    "catchments in Poland"
)
"""The data set's title as the data descriptions of 2.0.0 to 2.2.0 cite it (L's title)."""
CAMELS_AUTHORS = (
    "Brzezińska, W., Marcinkowski, P., Dolich, A., Perz, A. E., Maharjan, A., "
    "Piniewski, M., Kardel, I., Loritz, R., & Wrzesiński, D."
)
"""
L's ``<authors>`` of 2.0.0 to 2.2.0: „2 Citation” of their data descriptions
(``CAMELS_PL_Data_Description_v2.pdf`` of Zenodo record 23102156, MD5
8356c209e9015f94cffcb911148a87da; ``CAMELS_PL_Data_Description.pdf`` of record 23275336,
MD5 c5421c0a37325b31be531b2fd180ff8a, and of record 24725254, MD5
a835e5f5b645e34ff2f498cbf0f7454c; read on 2026-11-30 and 2026-12-25), in their order and form, which
puts Perz before Maharjan, unlike the records' creators (Nogat DEV §20, ECO-100).
"""
_CAMELS_ATTRIBUTION = (
    "Źródło danych: {authors} ({year}). {title} (Version {version}) [Dataset]. Zenodo. "
    "https://doi.org/{doi}, licencja CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/)"
)
_CAMELS_SCREEN = "Źródło: CAMELS-PL {version}, CC BY 4.0"
CAMELS_ATTRIBUTION_1_5 = (
    "Źródło danych: CAMELS-PL {version} (Brzezińska i in., {year}), "
    "https://doi.org/{doi}, licencja CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/)"
)
"""
L of Nogat standards 1.2 to 1.5, which Obserwator 3.4 and Kartograf 0.9 wrote: read as
the full L of the release its DOI names, never written (DEV-20.4, ECO-100).
"""
_CAMELS_PROCESSED = "Dane CAMELS-PL zostały przetworzone"
# ČHMÚ's CAMELS-CZ (ADR-073): LC, the citation its record asks for with the DOI of the
# record read (the record's own text names an older one), LCK, LCP, and EL, the credit
# of ERA5-Land with the words its licence prescribes. Nogat's table of provider lines
# holds no row of them yet: the wording is that of the plan it approved.
_CAMELS_CZ_SHORT = "CAMELS-CZ (ČHMÚ)"
CAMELS_CZ_AUTHORS = "Krejči, J. & Nearing, G."
"""The authors of LC, as the record's „How to Cite” spells them."""
CAMELS_CZ_YEAR = "2025"
CAMELS_CZ_TITLE = (
    "CAMELS-CZ: A catchment attributes and meteorology dataset for large-sample "
    "studies in Czechia"
)
"""The data set's title in the record's „How to Cite”."""
CAMELS_CZ_DOI = "10.5281/zenodo.17769325"
"""The DOI of the record whose files Obserwator reads."""
_CAMELS_CZ_ATTRIBUTION = (
    f"Źródło danych: {CAMELS_CZ_AUTHORS} ({CAMELS_CZ_YEAR}). {CAMELS_CZ_TITLE} "
    f"[Dataset]. Zenodo. https://doi.org/{CAMELS_CZ_DOI}, licencja CC BY-NC 4.0 "
    "(https://creativecommons.org/licenses/by-nc/4.0/)"
)
_CAMELS_CZ_SCREEN = "Źródło: CAMELS-CZ (ČHMÚ), CC BY-NC 4.0"
_CAMELS_CZ_PROCESSED = "Dane CAMELS-CZ zostały przetworzone"
_ERA5_LAND_ATTRIBUTION = (
    "Generated using or contains modified Copernicus Climate Change Service information "
    "2019. Neither the European Commission nor ECMWF is responsible for any use that may "
    "be made of the Copernicus information or data it contains. Muñoz Sabater, J. "
    "(2019): ERA5-Land hourly data from 1950 to present. Copernicus Climate Change "
    "Service (C3S) Climate Data Store (CDS). DOI: 10.24381/cds.e2161bac, licencja CC BY "
    "4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
_EOBS_ATTRIBUTION = (
    "We acknowledge the E-OBS dataset and the data providers in the ECA&D project "
    "(https://www.ecad.eu). Cornes, R., G. van der Schrier, E.J.M. van den Besselaar, "
    "and P.D. Jones. 2018: An Ensemble Version of the E-OBS Temperature and "
    "Precipitation Datasets, J. Geophys. Res. Atmos., 123. doi:10.1029/2017JD028200"
)
_G2DC_ATTRIBUTION = (
    "Źródło danych: G2DC-PL+ (Piniewski i in., 2020), "
    "https://doi.org/10.4121/uuid:a3bed3b8-e22a-4b68-8d75-7b87109c9feb, CC0 1.0 "
    "(https://creativecommons.org/publicdomain/zero/1.0/)"
)
_TERMS_EOBS = (
    "Regulamin danych E-OBS: https://www.ecad.eu/documents/ECAD_datapolicy.pdf"
)
# The words of Nogat DEV-20.8 that end the F part of a HEC-DSS record of `series hec`
# holding a value that is not verified (ADR-045), in the upper case of a pathname.
_HEC_UNVERIFIED = "DANE OPERACYJNE NIEZWERYFIKOWANE"
# Copernicus Marine (ADR-047): CM, the credit of licence 2.4(a) that every product with
# its data carries, verbatim or processed (Nogat DEV-20.14, ECO-104; one line, no
# processed text), in the licence's English; the service's name and its short form.
_CMEMS_ATTRIBUTION = (
    "Generated using E.U. Copernicus Marine Service Information; "
    "https://doi.org/10.48670/moi-00032"
)
_CMEMS_NAME = (
    "Copernicus Marine Service, Baltic Sea in situ near-real-time observations "
    "(INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032)"
)
_CMEMS_SHORT = "Copernicus Marine"
# SMHI (ADR-048): H and HP of Nogat DEV §20 (ECO-109; order 10, after CM), the
# institute's names. No terms line (H names the licence) and no short form.
_SMHI_SHORT = "SMHI"
_SMHI_NAME = "Sveriges meteorologiska och hydrologiska institut"
_SMHI_ATTRIBUTION = (
    f"Źródło danych: {_SMHI_NAME} ({_SMHI_SHORT}), https://opendata.smhi.se, licencja "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
_SMHI_PROCESSED = "Dane SMHI zostały przetworzone"
# Syke (ADR-048): Y and YP of Nogat DEV §20 (ECO-109; order 11, after SMHI), the
# institute's names and the data's (Syke asks both). No terms line, no short form.
_SYKE_SHORT = "Syke"
_SYKE_NAME = "Suomen ympäristökeskus"
_SYKE_ATTRIBUTION = (
    f"Źródło danych: {_SYKE_NAME} ({_SYKE_SHORT}), Hydrologiarajapinta, licencja "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
_SYKE_PROCESSED = "Dane Syke zostały przetworzone"
# FMI (ADR-048): F and FP of Nogat DEV §20 (ECO-109; order 12, after Syke), the
# institute's names. No terms line (F names the licence) and no short form.
_FMI_SHORT = "FMI"
_FMI_NAME = "Ilmatieteen laitos"
_FMI_ATTRIBUTION = (
    f"Źródło danych: {_FMI_NAME} ({_FMI_SHORT}), https://opendata.fmi.fi, licencja "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
_FMI_PROCESSED = "Dane FMI zostały przetworzone"

RETIRED_LINES = (
    "Dane pochodzą z serwisu hydrologicznego IMGW-PIB https://hydro.imgw.pl",
    "Dane IMGW-PIB można wykorzystywać nieodpłatnie do celów prywatnych "
    "(niezarobkowych). Wykorzystanie w działalności gospodarczej, na stronach z "
    "reklamami lub do celów wymienionych w regulaminie (m.in. planowanie w "
    "gospodarowaniu wodami, art. 317 Prawa wodnego) wymaga umowy z IMGW-PIB.",
    "Regulamin: https://danepubliczne.imgw.pl/regulations",
    "Regulamin: https://hydro.imgw.pl/#/regulamin",
    f"Regulamin: {_PMAXTP_PAGE}",
)
"""
Lines of earlier versions of Nogat DEV §20 that ECO-065 retired: H (the line of
hydro.imgw.pl), N (a summary of the IMGW-PIB terms) and the terms lines before they
named their terms. Series, catalogs and analyses stored before hold them; a reader never
carries them on (`obserwator.attribution`).
"""

MESSAGES = {
    "imgw_name": Text(_IMGW_NAME, _IMGW_NAME),
    # S and P of DEV-20.1 (IMGW-PIB data other than PMAXTP).
    "imgw_attribution": Text(
        f"Źródłem pochodzenia danych jest {_IMGW_NAME}",
        f"Źródłem pochodzenia danych jest {_IMGW_NAME}",
    ),
    "imgw_processed_attribution": Text(_IMGW_PROCESSED, _IMGW_PROCESSED),
    # PS, PP and M of DEV-20.2 (PMAXTP data).
    "pmaxtp_attribution": Text(
        f"Źródłem pochodzenia danych jest {_IMGW_NAME}, dane pochodzą ze strony "
        f"{_PMAXTP_PAGE}",
        f"Źródłem pochodzenia danych jest {_IMGW_NAME}, dane pochodzą ze strony "
        f"{_PMAXTP_PAGE}",
    ),
    "pmaxtp_processed_attribution": Text(_PMAXTP_PROCESSED, _PMAXTP_PROCESSED),
    "pmaxtp_monograph": Text(_PMAXTP_MONOGRAPH, _PMAXTP_MONOGRAPH),
    # C and CP of DEV-20.3 (ČHMÚ data, CC BY 4.0).
    "chmu_attribution": Text(_CHMU_ATTRIBUTION, _CHMU_ATTRIBUTION),
    "chmu_processed_attribution": Text(_CHMU_PROCESSED, _CHMU_PROCESSED),
    # G of DEV-20.9 and Z of DEV-20.11 (GUGiK and ČÚZK data: the packaged state borders,
    # ADR-018); `obserwator.attribution` fills in the products and days of the files.
    "gugik_attribution": Text(_GUGIK_ATTRIBUTION, _GUGIK_ATTRIBUTION),
    "cuzk_attribution": Text(_CUZK_ATTRIBUTION, _CUZK_ATTRIBUTION),
    # The terms lines RD, RH, RK of DEV-20.7 (every product with IMGW-PIB data).
    "imgw_terms_danepubliczne": Text(_TERMS_DANEPUBLICZNE, _TERMS_DANEPUBLICZNE),
    "imgw_terms_hydro": Text(_TERMS_HYDRO, _TERMS_HYDRO),
    "imgw_terms_pmaxtp": Text(_TERMS_PMAXTP, _TERMS_PMAXTP),
    # Gdańskie Wody's names (ADR-034), then its line, processed line and terms line:
    # drafts until its terms give their wording (Nogat DEV §20 holds no row of it, ADR-034 D9).
    "gdanskiewody_name": Text(_GDANSKIEWODY_NAME, _GDANSKIEWODY_NAME),
    "gdanskiewody_short_name": Text(_GDANSKIEWODY_SHORT, _GDANSKIEWODY_SHORT),
    "gdanskiewody_attribution": Text(
        _GDANSKIEWODY_ATTRIBUTION, _GDANSKIEWODY_ATTRIBUTION
    ),
    "gdanskiewody_processed_attribution": Text(
        _GDANSKIEWODY_PROCESSED, _GDANSKIEWODY_PROCESSED
    ),
    "gdanskiewody_terms": Text(_TERMS_GDANSKIEWODY, _TERMS_GDANSKIEWODY),
    # PIG-PIB's names, W (with its period and date filled per product), WP and RW of
    # Nogat DEV-20.13 (ADR-035).
    "pig_name": Text(_PIG_NAME, _PIG_NAME),
    "pig_short_name": Text(_PIG_SHORT, _PIG_SHORT),
    "pig_attribution": Text(_PIG_ATTRIBUTION, _PIG_ATTRIBUTION),
    "pig_processed_attribution": Text(_PIG_PROCESSED, _PIG_PROCESSED),
    "pig_terms": Text(_TERMS_PIG, _TERMS_PIG),
    # CAMELS-PL's names, L (the citation of its release, filled per product), LK (L's
    # short form for the strip) and LP, E of E-OBS, D of G2DC-PL+ and the terms line RE
    # (Nogat DEV-20.12, ADR-036, ECO-100).
    "camels_name": Text(CAMELS_TITLE, CAMELS_TITLE),
    "camels_short_name": Text(_CAMELS_SHORT, _CAMELS_SHORT),
    "camels_attribution": Text(_CAMELS_ATTRIBUTION, _CAMELS_ATTRIBUTION),
    "camels_screen_attribution": Text(_CAMELS_SCREEN, _CAMELS_SCREEN),
    "camels_processed_attribution": Text(_CAMELS_PROCESSED, _CAMELS_PROCESSED),
    "eobs_attribution": Text(_EOBS_ATTRIBUTION, _EOBS_ATTRIBUTION),
    "g2dc_attribution": Text(_G2DC_ATTRIBUTION, _G2DC_ATTRIBUTION),
    "eobs_terms": Text(_TERMS_EOBS, _TERMS_EOBS),
    # CAMELS-CZ's names, LC, LCK and LCP, and EL of ERA5-Land (ADR-073).
    "camels_cz_name": Text(CAMELS_CZ_TITLE, CAMELS_CZ_TITLE),
    "camels_cz_short_name": Text(_CAMELS_CZ_SHORT, _CAMELS_CZ_SHORT),
    "camels_cz_attribution": Text(_CAMELS_CZ_ATTRIBUTION, _CAMELS_CZ_ATTRIBUTION),
    "camels_cz_screen_attribution": Text(_CAMELS_CZ_SCREEN, _CAMELS_CZ_SCREEN),
    "camels_cz_processed_attribution": Text(_CAMELS_CZ_PROCESSED, _CAMELS_CZ_PROCESSED),
    "era5_land_attribution": Text(_ERA5_LAND_ATTRIBUTION, _ERA5_LAND_ATTRIBUTION),
    # Copernicus Marine's names and CM, the credit of licence 2.4(a) (Nogat DEV-20.14,
    # ADR-047): no processed text, no terms line, no short form.
    "cmems_name": Text(_CMEMS_NAME, _CMEMS_NAME),
    "cmems_short_name": Text(_CMEMS_SHORT, _CMEMS_SHORT),
    "cmems_attribution": Text(_CMEMS_ATTRIBUTION, _CMEMS_ATTRIBUTION),
    "hec_unverified": Text(_HEC_UNVERIFIED, _HEC_UNVERIFIED),
    # SMHI's names, H and HP (Nogat DEV §20, ADR-048 D10): no terms line, no short form.
    "smhi_name": Text(_SMHI_NAME, _SMHI_NAME),
    "smhi_short_name": Text(_SMHI_SHORT, _SMHI_SHORT),
    "smhi_attribution": Text(_SMHI_ATTRIBUTION, _SMHI_ATTRIBUTION),
    "smhi_processed_attribution": Text(_SMHI_PROCESSED, _SMHI_PROCESSED),
    # Syke's names, Y and YP (Nogat DEV §20, ADR-048 D10): no terms line, no short form.
    "syke_name": Text(_SYKE_NAME, _SYKE_NAME),
    "syke_short_name": Text(_SYKE_SHORT, _SYKE_SHORT),
    "syke_attribution": Text(_SYKE_ATTRIBUTION, _SYKE_ATTRIBUTION),
    "syke_processed_attribution": Text(_SYKE_PROCESSED, _SYKE_PROCESSED),
    # FMI's names, F and FP (Nogat DEV §20, ADR-048 D10): no terms line, no short form.
    "fmi_name": Text(_FMI_NAME, _FMI_NAME),
    "fmi_short_name": Text(_FMI_SHORT, _FMI_SHORT),
    "fmi_attribution": Text(_FMI_ATTRIBUTION, _FMI_ATTRIBUTION),
    "fmi_processed_attribution": Text(_FMI_PROCESSED, _FMI_PROCESSED),
}
