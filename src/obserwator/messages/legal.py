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
# signed-in user, so neither the wording it requires nor its terms are known (the
# providers plan's question 1, P9). `obserwator.attribution.provisional` marks them, and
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
"""The data set's title as the data descriptions of 2.0.0 and 2.1.0 cite it (L's title)."""
CAMELS_AUTHORS = (
    "Brzezińska, W., Marcinkowski, P., Dolich, A., Perz, A. E., Maharjan, A., "
    "Piniewski, M., Kardel, I., Loritz, R., & Wrzesiński, D."
)
"""
L's ``<authors>`` of 2.0.0 and 2.1.0: „2 Citation” of their data descriptions
(``CAMELS_PL_Data_Description_v2.pdf`` of Zenodo record 23102156, MD5
8356c209e9015f94cffcb911148a87da; ``CAMELS_PL_Data_Description.pdf`` of record 23275336,
MD5 c5421c0a37325b31be531b2fd180ff8a; read on 2026-11-30), in their order and form, which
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
# SMHI (ADR-048): H and HP of Nogat DEV §20 (step N, ECO-109; order 10, after CM), the
# institute's names. No terms line (H names the licence) and no short form.
_SMHI_SHORT = "SMHI"
_SMHI_NAME = "Sveriges meteorologiska och hydrologiska institut"
_SMHI_ATTRIBUTION = (
    f"Źródło danych: {_SMHI_NAME} ({_SMHI_SHORT}), https://opendata.smhi.se, licencja "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
_SMHI_PROCESSED = "Dane SMHI zostały przetworzone"
# Syke (ADR-048): Y and YP of Nogat DEV §20 (step N, ECO-109; order 11, after SMHI), the
# institute's names and the data's (Syke asks both). No terms line, no short form.
_SYKE_SHORT = "Syke"
_SYKE_NAME = "Suomen ympäristökeskus"
_SYKE_ATTRIBUTION = (
    f"Źródło danych: {_SYKE_NAME} ({_SYKE_SHORT}), Hydrologiarajapinta, licencja "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
_SYKE_PROCESSED = "Dane Syke zostały przetworzone"
# FMI (ADR-048): F and FP of Nogat DEV §20 (step N, ECO-109; order 12, after Syke), the
# institute's names. No terms line (F names the licence) and no short form.
_FMI_SHORT = "FMI"
_FMI_NAME = "Ilmatieteen laitos"
_FMI_ATTRIBUTION = (
    f"Źródło danych: {_FMI_NAME} ({_FMI_SHORT}), https://opendata.fmi.fi, licencja "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
_FMI_PROCESSED = "Dane FMI zostały przetworzone"
# LHMT (ADR-049): drafts of its line and its processed line (Nogat DEV §20 holds no row
# of it yet, the author decides its lines later), naming the service, the API's address
# and the licence as published (CC BY-SA 4.0; LHMT's terms, point 5, ask to name LHMT as
# the source). `obserwator.attribution.provisional` marks them, and no server serves the
# data they come with. No terms line (the line names the licence), no short form.
_LHMT_SHORT = "LHMT"
_LHMT_NAME = "Lietuvos hidrometeorologijos tarnyba prie Aplinkos ministerijos"
_LHMT_ATTRIBUTION = (
    f"Źródło danych: {_LHMT_NAME} ({_LHMT_SHORT}), https://api.meteo.lt, licencja "
    "CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/) (brzmienie robocze "
    "do czasu przyjęcia w Nogat DEV §20)"
)
_LHMT_PROCESSED = "Dane LHMT zostały przetworzone"
# LGT (ADR-049): drafts of its line and its processed line (Nogat DEV §20 holds no row
# of it yet, the author decides its lines later), naming the survey, the data set's page
# on data.gov.lt and the licence as published there (CC BY 4.0).
# `obserwator.attribution.provisional` marks them, and no server serves the data they
# come with. No terms line (the line names the licence), no short form.
_LGT_SHORT = "LGT"
_LGT_NAME = "Lietuvos geologijos tarnyba prie Aplinkos ministerijos"
_LGT_ATTRIBUTION = (
    f"Źródło danych: {_LGT_NAME} ({_LGT_SHORT}), https://data.gov.lt/datasets/1338/, "
    "licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/) (brzmienie "
    "robocze do czasu przyjęcia w Nogat DEV §20)"
)
_LGT_PROCESSED = "Dane LGT zostały przetworzone"
# LVĢMC (ADR-049): drafts of its line and its processed line (Nogat DEV §20 holds no row
# of it yet, the author decides its lines later), naming the centre, the data set's page
# on data.gov.lv and the licence as published there (CC0 1.0, which asks for no
# attribution). `obserwator.attribution.provisional` marks them, and no server serves
# the data they come with. No terms line (the line names the licence), no short form.
_LVGMC_SHORT = "LVĢMC"
_LVGMC_NAME = "Latvijas Vides, ģeoloģijas un meteoroloģijas centrs"
_LVGMC_ATTRIBUTION = (
    f"Źródło danych: {_LVGMC_NAME} ({_LVGMC_SHORT}), "
    "https://data.gov.lv/dati/dataset/hidrometeorologiskie-noverojumi, licencja CC0 1.0 "
    "(https://creativecommons.org/publicdomain/zero/1.0/) (brzmienie robocze do czasu "
    "przyjęcia w Nogat DEV §20)"
)
_LVGMC_PROCESSED = "Dane LVĢMC zostały przetworzone"
# Keskkonnaagentuur (ADR-049): drafts of its line and processed line until Nogat DEV §20
# adopts them (the author's decision of 2026-12-12: lines and serving decided later),
# the agency's name as its statute gives it. No terms line (the line names the licence)
# and no short form.
_KAUR_SHORT = "Keskkonnaagentuur"
_KAUR_NAME = "Keskkonnaagentuur"
_KAUR_ATTRIBUTION = (
    f"Źródło danych: {_KAUR_NAME} (KAUR), https://keskkonnaandmed.envir.ee, licencja "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/) (brzmienie robocze do "
    "czasu przyjęcia w Nogat DEV §20)"
)
_KAUR_PROCESSED = "Dane KAUR zostały przetworzone"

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
    # drafts until its terms give their wording (Nogat DEV §20 holds no row of it, P9).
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
    # LHMT's names, then the drafts of its line and processed line (ADR-049): no terms
    # line, no short form.
    "lhmt_name": Text(_LHMT_NAME, _LHMT_NAME),
    "lhmt_short_name": Text(_LHMT_SHORT, _LHMT_SHORT),
    "lhmt_attribution": Text(_LHMT_ATTRIBUTION, _LHMT_ATTRIBUTION),
    "lhmt_processed_attribution": Text(_LHMT_PROCESSED, _LHMT_PROCESSED),
    # LGT's names, then the drafts of its line and processed line (ADR-049): no terms
    # line, no short form.
    "lgt_name": Text(_LGT_NAME, _LGT_NAME),
    "lgt_short_name": Text(_LGT_SHORT, _LGT_SHORT),
    "lgt_attribution": Text(_LGT_ATTRIBUTION, _LGT_ATTRIBUTION),
    "lgt_processed_attribution": Text(_LGT_PROCESSED, _LGT_PROCESSED),
    # LVĢMC's names, then the drafts of its line and processed line (ADR-049): no terms
    # line, no short form.
    "lvgmc_name": Text(_LVGMC_NAME, _LVGMC_NAME),
    "lvgmc_short_name": Text(_LVGMC_SHORT, _LVGMC_SHORT),
    "lvgmc_attribution": Text(_LVGMC_ATTRIBUTION, _LVGMC_ATTRIBUTION),
    "lvgmc_processed_attribution": Text(_LVGMC_PROCESSED, _LVGMC_PROCESSED),
    # Keskkonnaagentuur's names and the drafts of its line and processed line (ADR-049):
    # provisional until Nogat DEV §20 adopts them; no terms line, no short form.
    "kaur_name": Text(_KAUR_NAME, _KAUR_NAME),
    "kaur_short_name": Text(_KAUR_SHORT, _KAUR_SHORT),
    "kaur_attribution": Text(_KAUR_ATTRIBUTION, _KAUR_ATTRIBUTION),
    "kaur_processed_attribution": Text(_KAUR_PROCESSED, _KAUR_PROCESSED),
}
