"""
The attribution lines and the terms lines that the data providers require (ADR-012).

A product is anything Obserwator shows, writes or returns with a provider's data
or with values derived from them (Nogat DEV §20, ECO-060, ECO-065): an envelope of
a command, a line of the CLI, an export, a stored series, catalog or PMAXTP cell, a
plain download, a web page. Every product takes its lines from here, and the
texts come from the one catalog area ``legal`` (`obserwator.messages.legal`):

============  ================================================================
Origin        Data
============  ================================================================
imgw          IMGW-PIB archives and current data of danepubliczne.imgw.pl
imgw_hydro    operational data, station locations and station details of
              hydro.imgw.pl (and of its backend hydro-back.imgw.pl)
pmaxtp        PMAXTP of powietrze.imgw.pl and klimat.imgw.pl (own terms)
chmu          ČHMÚ open data (CC BY 4.0)
camels_pl     CAMELS-PL (CC BY 4.0, ADR-036): L, the citation of the release its data
              description asks for (authors, year, title, version, DOI), LP, and S, P
              and the terms line RD of IMGW-PIB, whose gauges, discharge, water levels
              and catchment boundaries every value of it is tied to (Nogat DEV-20.12,
              ECO-088, ECO-100)
e_obs         what CAMELS-PL derived from E-OBS: E and the terms line RE
g2dc_pl       what CAMELS-PL derived from G2DC-PL+ (CC0 1.0): D
pig           PIG-PIB's groundwater monitoring of cbdgmapa.pgi.gov.pl (CC BY 4.0 by
              dane.gov.pl's dataset 170, ADR-035): W with the period and the date of
              each product, WP, and its terms line RW
cmems         Copernicus Marine's Baltic in situ observations (ADR-047): CM, the
              credit of its licence 2.4(a), for every product, verbatim or processed
              (Nogat DEV-20.14, ECO-104); no processed text, no terms line
smhi          SMHI's metobs and hydroobs of opendata.smhi.se (CC BY 4.0, ADR-048): H and
              HP (Nogat DEV §20, ECO-109); no terms line
syke          Syke's Hydrologiarajapinta of rajapinnat.ymparisto.fi (CC BY 4.0,
              ADR-048): Y and YP (Nogat DEV §20, ECO-109); no terms line
fmi           FMI's open data WFS of opendata.fmi.fi (CC BY 4.0, ADR-048): F and FP
              (Nogat DEV §20, ECO-109); no terms line
gugik         the state border of Poland from PRG of GUGiK (ADR-018)
cuzk          the state border of Czechia from RÚIAN of ČÚZK (CC BY 4.0, ADR-018)
gdanskiewody  Gdańskie Wody's measurements of pomiary.gdanskiewody.pl (ADR-034):
              drafts of its lines while its terms are unknown (`provisional`)
lhmt          LHMT's Meteo LT API of api.meteo.lt (CC BY-SA 4.0, ADR-049): drafts of
              its line and processed line until the author decides them
              (`provisional`); no terms line
lgt           LGT's groundwater measurements of get.data.gov.lt (CC BY 4.0, ADR-049):
              drafts of its line and processed line until the author decides them
              (`provisional`); no terms line
lvgmc         LVĢMC's hydrometeorological observations of data.gov.lv (CC0 1.0,
              ADR-049): drafts of its line and processed line until the author decides
              them (`provisional`); no terms line
kaur          Keskkonnaagentuur's open data of keskkonnaandmed.envir.ee (CC BY 4.0,
              ADR-049): drafts of its line and processed line until Nogat DEV §20
              adopts them (`provisional`); no terms line
============  ================================================================

A verbatim copy of a provider file carries the source lines (IMGW-PIB ``S``,
PMAXTP ``PS`` and ``M``, ČHMÚ ``C``, PIG-PIB ``W``, SMHI ``H``, Syke ``Y``, FMI ``F``);
data that were parsed, harmonised, reformatted, aggregated or used to compute a result
also carry the processed lines (``P``, ``PP``, ``CP``, ``WP``, ``HP``, ``YP``, ``FP``).
The packaged borders are always processed data (simplified), and their one line each,
GUGiK's ``G`` and ČÚZK's ``Z``, names the product and the days of the packaged file
(`obserwator._borders`) and says so.
IMGW-PIB data of any origin carry the links to the terms that apply (``RD``, ``RH``,
``RK``), PIG-PIB's data the link to PIG-PIB's terms of reuse (``RW``), never a summary
of them. Lines of several origins merge in the order of the standard, each once, so
equal lines of different tools merge byte for byte.

PIG-PIB's W names when the data were created and acquired (Nogat DEV-20.13, in G's
forms): ``<period>`` the year of the readings or hours of the product, or the first and
the last joined by an en dash, and ``<date>`` the day of the capture its data come
from, or the first and the last joined by a spaced en dash. Each product fills them
(`attribution` with ``period`` and ``date``, `years_text`, `days_text`); W lines of
several products merge into one W spanning them all, and a W left unfilled (the
placeholders of the table, only where a product names no data) gives way to a filled one.

A stored product (a series, catalog or analysis written before ECO-065) may hold lines
the standard has retired: `carried` derives the lines of a stored product from the
origins of its data and keeps only another tool's own lines from what was stored. A
product written before ECO-071 may hold CP with the processing in parentheses („Dane
ČHMÚ zostały przetworzone (…)”, of Obserwator or of Hydrolog): every `Attribution`
holds it as CP, once.

A provider fed by files (ADR-033) declares its own origin, named by its acronym, with
the line of its provider file and its optional processed line (`declare_origin`): its
lines follow every line of the standard (S … Z), in the order the deployment declares
them, its text before its processed line (DEV-20.4 and Nogat's table of provider lines,
P9).

A provider of the class ``other`` (Nogat plan 2026-11-20, P8, P11; Gdańskie Wody and
every provider fed by files) and PIG-PIB, a state service but no hydro-meteorological
one (Nogat plan 2026-11-27, S5), have one more line after their own: the notice that
the data do not come from a national hydro-meteorological service (and, in the
provider's words, that they are unverified where it says so). It is no line of DEV
§20, yet every product with the provider's data carries it beside them, so a file keeps
the distinction after it leaves the GUI. Gdańskie Wody's lines are drafts until its
terms are known, LHMT's, LGT's and LVĢMC's until the author decides them,
Keskkonnaagentuur's until Nogat DEV §20 adopts them (`provisional`, ADR-034, ADR-049):
no server serves their data.

CAMELS-PL's L is the citation that the data description of the release its data come
from asks for (Nogat DEV §20, ECO-100): its authors, year, title, version and DOI, which
each product fills from the release it read (`attribution` with ``release``,
`release_line`; `obserwator._camels.RELEASES`), as PIG-PIB's W is filled. Distinct
releases keep their own L, and an L left unfilled (the placeholders of the table, only
where a product names no release) gives way to a filled one. The L of standards 1.2 to
1.5 („Źródło danych: CAMELS-PL <version> (Brzezińska i in., <year>), …”), which
Obserwator 3.4 and Kartograf 0.9 wrote, is the full L of the release its DOI names:
every `Attribution` holds it so, once (DEV-20.4), so a stored product keeps its bytes
until rebuilt and is read with the full L.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import TYPE_CHECKING, Literal

from obserwator._borders import CZECHIA, POLAND, border
from obserwator._camels import release as known_release
from obserwator._camels import release_of_doi
from obserwator.messages import localize, message
from obserwator.messages.legal import CAMELS_ATTRIBUTION_1_5, RETIRED_LINES

if TYPE_CHECKING:
    from obserwator.providers import ProviderAdapter

__all__ = [
    "ORIGINS",
    "Attribution",
    "Origin",
    "attribution",
    "border_origin",
    "carried",
    "dataset_origin",
    "dataset_origins",
    "days_text",
    "declare_origin",
    "fill",
    "fillable",
    "filled",
    "fills",
    "origins",
    "provider_origin",
    "provisional",
    "release_line",
    "years_text",
]

Origin = str
"""
Origin of provider data with its own attribution and terms: one of `ORIGINS` or the
acronym of a provider fed by files (`declare_origin`).
"""
ORIGINS: tuple[Origin, ...] = (
    "imgw",
    "imgw_hydro",
    "pmaxtp",
    "chmu",
    "camels_pl",
    "e_obs",
    "g2dc_pl",
    "pig",
    "cmems",
    "smhi",
    "syke",
    "fmi",
    "gugik",
    "cuzk",
    "gdanskiewody",
    "lhmt",
    "lgt",
    "lvgmc",
    "kaur",
)
"""Every origin of the packaged providers and borders, in the order of their lines."""

# Plain text: the legal wordings are one text in every language.
_S = str(message("legal.imgw_attribution"))
_P = str(message("legal.imgw_processed_attribution"))
_PS = str(message("legal.pmaxtp_attribution"))
_PP = str(message("legal.pmaxtp_processed_attribution"))
_M = str(message("legal.pmaxtp_monograph"))
_C = str(message("legal.chmu_attribution"))
_CP = str(message("legal.chmu_processed_attribution"))
_RD = str(message("legal.imgw_terms_danepubliczne"))
_RH = str(message("legal.imgw_terms_hydro"))
_RK = str(message("legal.imgw_terms_pmaxtp"))
# PIG-PIB (ADR-035, Nogat DEV-20.13): W in the form of the table, its placeholders
# kept, WP and RW.
_W = str(message("legal.pig_attribution", period="<period>", date="<date>"))
_WP = str(message("legal.pig_processed_attribution"))
_RW = str(message("legal.pig_terms"))
# Copernicus Marine (ADR-047): CM, one line for every product (Nogat DEV-20.14).
_CM = str(message("legal.cmems_attribution"))
# SMHI (ADR-048): H and HP, order 10 of Nogat DEV §20, after CM.
_H = str(message("legal.smhi_attribution"))
_HP = str(message("legal.smhi_processed_attribution"))
# Syke (ADR-048): Y and YP, order 11 of Nogat DEV §20, after SMHI.
_Y = str(message("legal.syke_attribution"))
_YP = str(message("legal.syke_processed_attribution"))
# FMI (ADR-048): F and FP, order 12 of Nogat DEV §20, after Syke.
_F = str(message("legal.fmi_attribution"))
_FP = str(message("legal.fmi_processed_attribution"))
# Gdańskie Wody (ADR-034): drafts of its line, its processed line and its terms line,
# and P8's notice of a provider of the class "other" in its words (always Polish).
_GW = str(message("legal.gdanskiewody_attribution"))
_GWP = str(message("legal.gdanskiewody_processed_attribution"))
_GWN = localize(message("datasets.source_notice_gdanskiewody"), "pl")
_RG = str(message("legal.gdanskiewody_terms"))
# LHMT (ADR-049): drafts of its line and its processed line, after Gdańskie Wody's.
_LT = str(message("legal.lhmt_attribution"))
_LTP = str(message("legal.lhmt_processed_attribution"))
# LGT (ADR-049): drafts of its line and its processed line, after LHMT's.
_LG = str(message("legal.lgt_attribution"))
_LGP = str(message("legal.lgt_processed_attribution"))
# LVĢMC (ADR-049): drafts of its line and its processed line, after LGT's.
_LV = str(message("legal.lvgmc_attribution"))
_LVP = str(message("legal.lvgmc_processed_attribution"))
# Keskkonnaagentuur (ADR-049): drafts of its line and its processed line, until Nogat
# DEV §20 adopts them (the author decides its lines and serving later).
_KA = str(message("legal.kaur_attribution"))
_KAP = str(message("legal.kaur_processed_attribution"))
# PIG-PIB's P8 notice of the class "other", after its lines (always Polish).
_WN = localize(message("datasets.source_notice_pig"), "pl")
# CAMELS-PL (ADR-036, Nogat DEV-20.12, ECO-100): L in the form of the table, its
# placeholders kept (each product fills them with the citation of its release), LP; E and
# the terms line RE of the E-OBS series; D of G2DC-PL+.
_L = str(
    message(
        "legal.camels_attribution",
        authors="<authors>",
        year="<year>",
        title="<title>",
        version="<version>",
        doi="<doi>",
    )
)
# L of standards 1.2 to 1.5 (Obserwator 3.4, Kartograf 0.9), read as the full L (ECO-100).
_L_OLD = CAMELS_ATTRIBUTION_1_5.format(version="<version>", year="<year>", doi="<doi>")
_LP = str(message("legal.camels_processed_attribution"))
_E = str(message("legal.eobs_attribution"))
_D = str(message("legal.g2dc_attribution"))
_RE = str(message("legal.eobs_terms"))

# A filled W: its period (a year, or two joined by an en dash) and its date (a day, or
# two joined by a spaced en dash) in the places of the table's placeholders.
_W_FILLED = re.compile(
    re.escape(_W)
    .replace(re.escape("<period>"), r"(?P<period>[0-9]{4}(?:–[0-9]{4})?)")
    .replace(
        re.escape("<date>"),
        r"(?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2}(?: – [0-9]{4}-[0-9]{2}-[0-9]{2})?)",
    )
)
# A filled L: the citation of a release in the places of the table's placeholders, its
# authors without parentheses, before „ (<year>). ”, its title before „ (Version ”.
_L_FILLED = re.compile(
    re.escape(_L)
    .replace(re.escape("<authors>"), r"(?P<authors>[^()]+?)")
    .replace(re.escape("<year>"), r"(?P<year>[0-9]{4})")
    .replace(re.escape("<title>"), r"(?P<title>.+?)")
    .replace(re.escape("<version>"), r"(?P<version>[0-9]+\.[0-9]+\.[0-9]+)")
    .replace(re.escape("<doi>"), r"(?P<doi>10\.[0-9]{4,9}/[^\s,()]+)")
)
# A filled L of standards 1.2 to 1.5: a release, the year of its record and its DOI.
_L_OLD_FILLED = re.compile(
    re.escape(_L_OLD)
    .replace(re.escape("<version>"), r"(?P<version>[0-9]+\.[0-9]+\.[0-9]+)")
    .replace(re.escape("<year>"), r"(?P<year>[0-9]{4})")
    .replace(re.escape("<doi>"), r"(?P<doi>10\.[0-9]{4,9}/[^\s,()]+)")
)

# The order of DEV-20.7 (terms lines); `_attribution_order` gives that of DEV-20.4.
_TERMS_ORDER = (_RD, _RH, _RK, _RE, _RW, _RG)
# Lines earlier versions of the standard required (ECO-065), never carried on.
_RETIRED = frozenset(RETIRED_LINES)
# CP of a product written before ECO-071 began so and named the processing in
# parentheses after it (DEV-20.4).
_OLD_CP = f"{_CP} ("
# Lines of an origin with fixed texts: of a verbatim copy, added by processing, the
# terms lines.
_LINES: dict[Origin, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "imgw": ((_S,), (_P,), (_RD,)),
    "imgw_hydro": ((_S,), (_P,), (_RH,)),
    "pmaxtp": ((_PS, _M), (_PP,), (_RK,)),
    "chmu": ((_C,), (_CP,), ()),
    # L with its placeholders: `attribution` fills them per product (ADR-036). S, P and
    # RD stand with every product of CAMELS-PL, a verbatim copy of its ZIP included:
    # its values are of IMGW-PIB's gauges and catchments, data IMGW-PIB published and
    # CAMELS-PL processed (DEV-20.12, ECO-088).
    "camels_pl": ((_S, _P, _L), (_LP,), (_RD,)),
    "e_obs": ((_E,), (), (_RE,)),
    "g2dc_pl": ((_D,), (), ()),
    # W with its placeholders: `attribution` fills them per product (ADR-035). P8's
    # notice of the class "other" follows the lines, verbatim or processed.
    "pig": ((_W, _WN), (_WP,), (_RW,)),
    # CM credits every product, a verbatim copy and processed data alike (2.4(a)).
    "cmems": ((_CM,), (), ()),
    "smhi": ((_H,), (_HP,), ()),
    "syke": ((_Y,), (_YP,), ()),
    "fmi": ((_F,), (_FP,), ()),
    # P8's notice is carried with the data, verbatim or processed, after the lines.
    "gdanskiewody": ((_GW, _GWN), (_GWP,), (_RG,)),
    "lhmt": ((_LT,), (_LTP,), ()),
    "lgt": ((_LG,), (_LGP,), ()),
    "lvgmc": ((_LV,), (_LVP,), ()),
    "kaur": ((_KA,), (_KAP,), ()),
}
# The origins whose lines are drafts: the provider's terms, and so the wording they
# require, are not known yet (ADR-034), or the author has not decided the lines of
# terms that are known (LHMT, LGT, LVĢMC, ADR-049) or the standard has not adopted them
# yet (Keskkonnaagentuur, ADR-049). No server serves the data of such an origin.
_PROVISIONAL: frozenset[Origin] = frozenset(
    {"gdanskiewody", "lhmt", "lgt", "lvgmc", "kaur"}
)
# The origin of the data of each packaged border.
_BORDER_ORIGINS: dict[str, Origin] = {POLAND: "gugik", CZECHIA: "cuzk"}
# The origins of the providers fed by files, in the order the deployment declares them
# (`declare_origin`), with their lines as in `_LINES`.
_DECLARED: dict[Origin, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {}


def declare_origin(
    origin: Origin,
    line: str,
    processed: str | None = None,
    notice: str | None = None,
) -> None:
    """
    Declare the origin of a provider fed by files and its lines (ADR-033).

    The registry calls this once for each provider file as it is imported; its lines
    follow every line of the standard in `attribution` and every merge.

    Parameters
    ----------
    origin : str
        The provider's acronym: no origin of `ORIGINS` and none declared before.
    line : str
        The line every product with its data carries.
    processed : str or None, optional
        The line a product of its processed data carries after ``line``.
    notice : str or None, optional
        P8's notice of a provider of the class ``other`` (its adapter's
        ``source_notice`` in Polish), which every product with its data carries after
        its lines, verbatim or processed.

    Raises
    ------
    ValueError
        If ``origin`` is taken (a program error: the registry checks the ids).
    """
    if origin in ORIGINS or origin in _DECLARED:
        raise ValueError(f"The origin {origin!r} is taken")
    _DECLARED[origin] = (
        (line, notice) if notice else (line,),
        (processed,) if processed else (),
        (),
    )
    _attribution_order.cache_clear()


def origins() -> tuple[Origin, ...]:
    """
    Every origin: those of `ORIGINS`, then those of the providers fed by files.

    Returns
    -------
    tuple of str
        The origins in the order of their lines.
    """
    return ORIGINS + tuple(_DECLARED)


def provisional(origin: Origin, /) -> bool:
    """
    Whether the lines of an origin are drafts: their wording is not settled yet.

    Gdańskie Wody's regulamin is shown only to a signed-in user (ADR-034, the providers
    plan's question 1): its line, processed line and terms line are drafts until the
    terms give their wording. LHMT's terms are known (CC BY-SA 4.0 and its own, ADR-049)
    but its lines are not decided yet: its line and processed line are drafts too, as
    LGT's (CC BY 4.0) and LVĢMC's (CC0 1.0) are (ADR-049), and Keskkonnaagentuur's
    line and processed line are drafts until Nogat DEV §20 adopts them (ADR-049: its
    lines and serving are decided later). Their data are stored and read by the CLI and
    the library with these drafts, and no server serves them (`obserwator.instance`).

    Parameters
    ----------
    origin : str
        An origin of `origins`.

    Returns
    -------
    bool
        True for an origin whose lines are drafts; False for every other.
    """
    return origin in _PROVISIONAL


@cache
def _border_lines() -> dict[Origin, str]:
    """G of PRG and Z of RÚIAN, with the products and days of the packaged borders."""
    poland, czechia = border(POLAND), border(CZECHIA)
    return {
        "gugik": str(
            message(
                "legal.gugik_attribution",
                products=poland.product,
                period=poland.created[:4],
                date=poland.acquired,
            )
        ),
        "cuzk": str(
            message(
                "legal.cuzk_attribution",
                products=czechia.product,
                date=czechia.acquired,
            )
        ),
    }


@cache
def _attribution_order() -> tuple[str, ...]:
    """
    The attribution lines in the order of DEV-20.4.

    S, P, PS, PP, M, C, CP, L, LP, E, D, W, WP, CM, H, HP, Y, YP, F, FP, G, Z.

    PIG-PIB's P8 notice follows WP and CM follows it (Nogat DEV-20.14: order 9, before
    the geodata), SMHI's H and HP follow CM (order 10, ECO-109), Syke's Y and YP follow
    them (order 11), FMI's F and FP follow Syke's (order 12), a filled W takes the
    place of the table's W, a filled L that of the
    table's L (`_key`). Gdańskie Wody's drafts follow (Nogat's
    table of provider lines holds no row of it yet), then LHMT's, LGT's, LVĢMC's and
    Keskkonnaagentuur's drafts (none either, ADR-049), then the lines of the providers
    fed by files, in the order they were declared (`declare_origin`): of each its text,
    its processed line, then P8's notice of its class, each line once.
    """
    borders = _border_lines()
    after = tuple(
        line
        for source, extra, _ in (
            _LINES["gdanskiewody"],
            _LINES["lhmt"],
            _LINES["lgt"],
            _LINES["lvgmc"],
            _LINES["kaur"],
            *_DECLARED.values(),
        )
        for line in (*source[:1], *extra, *source[1:])
    )
    return tuple(
        dict.fromkeys(
            (
                _S,
                _P,
                _PS,
                _PP,
                _M,
                _C,
                _CP,
                _L,
                _LP,
                _E,
                _D,
                _W,
                _WP,
                _WN,
                _CM,
                _H,
                _HP,
                _Y,
                _YP,
                _F,
                _FP,
                borders["gugik"],
                borders["cuzk"],
                *after,
            )
        )
    )


def _lines(origin: Origin) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Lines of an origin: of a verbatim copy, added by processing, the terms lines."""
    fixed = _LINES.get(origin) or _DECLARED.get(origin)
    return fixed if fixed is not None else ((_border_lines()[origin],), (), ())


def _key(line: str) -> str:
    """
    The place of a line in the order.

    An old CP or L takes the place of its current line (`_current`), a filled W that of
    the table's W, a filled L that of the table's L.
    """
    line = _current(line)
    if _W_FILLED.fullmatch(line):
        return _W
    return _L if _L_FILLED.fullmatch(line) else line


def _ordered(order: tuple[str, ...], lines: Iterable[str]) -> tuple[str, ...]:
    """``lines`` once each: the known ones in ``order``, any other after them."""
    given = dict.fromkeys(lines)
    places = {line: index for index, line in enumerate(order)}
    known = sorted(
        (line for line in given if _key(line) in places),
        key=lambda line: places[_key(line)],
    )
    return tuple(known) + tuple(line for line in given if _key(line) not in places)


def _merged_w(lines: Iterable[str]) -> str:
    """
    One W of several: the years and the days of every filled one, first to last.

    The table's W (its placeholders) gives way to any filled W; alone it stays.
    """
    years: set[int] = set()
    days: set[date] = set()
    for line in lines:
        found = _W_FILLED.fullmatch(line)
        if found is None:
            continue
        years.update(int(year) for year in found["period"].split("–"))
        days.update(date.fromisoformat(day) for day in found["date"].split(" – "))
    if not years:
        return _W
    return _filled_w(years_text(years), days_text(days))


def _current(line: str) -> str:
    """
    A line as the standard words it now: an old CP as CP, an old L as the full L.

    CP written before ECO-071 named the processing in parentheses; the L of standards 1.2
    to 1.5 is the full L of the release its DOI names (ECO-100), its table form the
    table's L. An old L naming a DOI of no release Obserwator supports stays as it is.
    """
    if line.startswith(_OLD_CP) and line.endswith(")"):
        return _CP
    if line == _L_OLD:
        return _L
    old = _L_OLD_FILLED.fullmatch(line)
    known = None if old is None else release_of_doi(old["doi"])
    return line if known is None else release_line(known.version)


def _canonical(lines: Iterable[str]) -> tuple[str, ...]:
    """
    ``lines`` once each: old lines as now, every W one, an unfilled L gone beside a filled.

    An old CP and an old L are read as their current lines (`_current`), so a product
    holding both forms of one L carries it once, in full; W lines of several products
    merge into one, in the place of the first (`_merged_w`); the L of distinct releases
    stay apart, and the table's L (its placeholders) gives way to any filled L.
    """
    unique = dict.fromkeys(_current(line) for line in lines)
    if _L in unique and any(_L_FILLED.fullmatch(line) for line in unique):
        del unique[_L]
    pig = [line for line in unique if _key(line) == _W]
    if len(pig) < 2:
        return tuple(unique)
    merged = _merged_w(pig)
    kept: list[str] = []
    for line in unique:
        if line not in pig:
            kept.append(line)
        elif merged not in kept:
            kept.append(merged)
    return tuple(kept)


def years_text(years: Iterable[int], /) -> str:
    """
    ``<period>`` of PIG-PIB's W (G's form): a year, or the first and the last.

    Parameters
    ----------
    years : iterable of int
        The years of the readings or hours of a product.

    Returns
    -------
    str
        ``"2026"``, or ``"2025–2026"`` joined by an en dash.

    Raises
    ------
    ValueError
        If ``years`` is empty.
    """
    found = sorted(set(years))
    if not found:
        raise ValueError("A period needs at least one year")
    first, last = found[0], found[-1]
    return str(first) if first == last else f"{first}–{last}"


def days_text(days: Iterable[date], /) -> str:
    """
    ``<date>`` of PIG-PIB's W (G's form): a day, or the first and the last.

    Parameters
    ----------
    days : iterable of datetime.date
        The days of the captures a product's data come from.

    Returns
    -------
    str
        ``"2026-11-24"``, or ``"2026-11-24 – 2026-12-01"`` joined by a spaced en dash.

    Raises
    ------
    ValueError
        If ``days`` is empty.
    """
    found = sorted(set(days))
    if not found:
        raise ValueError("A date needs at least one day")
    first, last = found[0].isoformat(), found[-1].isoformat()
    return first if first == last else f"{first} – {last}"


def _filled_w(period: str, day: str) -> str:
    """PIG-PIB's W with its period and date (`years_text`, `days_text`)."""
    line = str(message("legal.pig_attribution", period=period, date=day))
    if not _W_FILLED.fullmatch(line):
        raise ValueError(f"Invalid period {period!r} or date {day!r} of W")
    return line


def release_line(release: str, /) -> str:
    """
    CAMELS-PL's L of a release: the citation its data description asks for.

    Parameters
    ----------
    release : str
        A release Obserwator supports (`obserwator._camels.RELEASES`), e.g.
        ``"2.1.0"``.

    Returns
    -------
    str
        L of Nogat DEV §20 with the authors, year and title of the release's citation,
        its version and its DOI, never the concept DOI, which names no release
        (ECO-100).

    Raises
    ------
    ValueError
        If Obserwator supports no such release (a program error: products name the
        release they read).

    Examples
    --------
    >>> release_line("2.1.0")
    'Źródło danych: Brzezińska, W., Marcinkowski, P., Dolich, A., Perz, A. E., Maharjan, A., Piniewski, M., Kardel, I., Loritz, R., & Wrzesiński, D. (2026). CAMELS-PL: hydro-meteorological time series and landscape attributes for 869 catchments in Poland (Version 2.1.0) [Dataset]. Zenodo. https://doi.org/10.5281/zenodo.23275336, licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)'
    """
    known = known_release(release)
    if known is None:
        raise ValueError(f"No CAMELS-PL release {release!r}")
    return str(
        message(
            "legal.camels_attribution",
            authors=known.authors,
            year=known.year,
            title=known.title,
            version=known.version,
            doi=known.doi,
        )
    )


def fillable(formula: str, /) -> bool:
    """
    Whether a license formula has placeholders each product fills (PIG-PIB's W, L).

    Parameters
    ----------
    formula : str
        The attribution formula of a dataset's license (`obserwator.datasets.License`).

    Returns
    -------
    bool
        True for PIG-PIB's W with ``<period>`` and ``<date>`` (ADR-035) and for
        CAMELS-PL's L with ``<authors>``, ``<year>``, ``<title>``, ``<version>`` and
        ``<doi>`` (ADR-036, ECO-100).
    """
    return formula in (_W, _L)


def fills(formula: str, /) -> Literal["W", "L"] | None:
    """
    Which line of the table a license formula with placeholders is.

    Parameters
    ----------
    formula : str
        The attribution formula of a dataset's license (`obserwator.datasets.License`).

    Returns
    -------
    {"W", "L"} or None
        ``W`` for PIG-PIB's W, filled with the period and the date of a product's
        data (ADR-035); ``L`` for CAMELS-PL's L, filled with the release they come
        from (ADR-036); None for a formula without placeholders (`fillable`).

    Examples
    --------
    >>> from obserwator.datasets import get_dataset
    >>> fills(get_dataset("pl.camels.forcing_g2dc_daily").license.attribution)
    'L'
    >>> fills(get_dataset("pl.imgw.hydro_daily").license.attribution) is None
    True
    """
    if formula == _W:
        return "W"
    return "L" if formula == _L else None


def fill(
    formula: str,
    /,
    *,
    period: str | None = None,
    date: str | None = None,
    release: str | None = None,
) -> str:
    """
    A license formula with its placeholders filled: the ``attribution`` of a sidecar.

    Parameters
    ----------
    formula : str
        The attribution formula of a dataset's license.
    period, date : str or None, optional
        Of PIG-PIB's W: the years of the version's data (`years_text`) and the days
        of the captures it comes from (`days_text`).
    release : str or None, optional
        Of CAMELS-PL's L: the release the version's data come from.

    Returns
    -------
    str
        PIG-PIB's W with its period and date, CAMELS-PL's L of its release; any other
        formula unchanged.

    Raises
    ------
    ValueError
        If W lacks ``period`` or ``date`` or either is not in G's form, or L lacks
        ``release`` or names one Obserwator does not support.
    """
    if formula == _W:
        if period is None or date is None:
            raise ValueError("PIG-PIB's W needs both its period and its date")
        return _filled_w(period, date)
    if formula == _L:
        if release is None:
            raise ValueError("CAMELS-PL's L needs its release")
        return release_line(release)
    return formula


def filled(lines: Iterable[str], /) -> tuple[str, ...]:
    """
    The lines among ``lines`` that fill a formula: PIG-PIB's W, CAMELS-PL's L.

    Parameters
    ----------
    lines : iterable of str
        Lines a product holds, e.g. those of an ``ATTRIBUTION.txt``.

    Returns
    -------
    tuple of str
        The W lines whose period and date are filled and the L lines whose citation
        is, in the order given; an L of standards 1.2 to 1.5 as the full L of its
        release (ECO-100).
    """
    current = (_current(line) for line in lines)
    return tuple(
        line
        for line in current
        if _W_FILLED.fullmatch(line) or _L_FILLED.fullmatch(line)
    )


# „Regulamin <whose terms>: <address>”: the first word of every terms line (DEV §20).
_TERMS_WORD = _RD.split(" ", 1)[0] + " "


def _is_terms(line: str) -> bool:
    """Whether a line is a terms line: one of the standard's or of its form."""
    return line in _TERMS_ORDER or (line.startswith(_TERMS_WORD) and ": " in line)


@dataclass(frozen=True)
class Attribution:
    """
    The lines a product with provider data carries (ADR-012, Nogat DEV §20).

    ``a | b`` merges two products' lines (a product made from both), each
    line once and in the order of the standard. The attribution lines are kept
    once each, a CP written before ECO-071 („Dane ČHMÚ zostały przetworzone
    (…)”) becomes the canonical CP and an L of standards 1.2 to 1.5 the full L of
    its release (DEV-20.4, ECO-100).

    Attributes
    ----------
    attribution : tuple of str
        The attribution lines in the order ``S, P, PS, PP, M, C, CP, G, Z``;
        empty for a product without provider data.
    terms_notice : tuple of str
        The links to the terms of IMGW-PIB data that apply (``RD``, ``RH``,
        ``RK``); empty without IMGW-PIB data.
    """

    attribution: tuple[str, ...] = ()
    terms_notice: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Hold an old CP as CP, an old L as L, each line once (DEV-20.4, ECO-100)."""
        object.__setattr__(self, "attribution", _canonical(self.attribution))

    def __or__(self, other: Attribution) -> Attribution:
        """The lines of both, each once, in the order of the standard."""
        return Attribution(
            _ordered(_attribution_order(), (*self.attribution, *other.attribution)),
            _ordered(_TERMS_ORDER, (*self.terms_notice, *other.terms_notice)),
        )

    def __bool__(self) -> bool:
        """Whether there is any line."""
        return bool(self.attribution or self.terms_notice)

    @property
    def lines(self) -> tuple[str, ...]:
        """The attribution lines followed by the terms lines, as a file shows them."""
        return self.attribution + self.terms_notice

    @classmethod
    def from_lines(cls, lines: Iterable[str]) -> Attribution:
        """
        Read back the lines of a file: the terms lines apart, every other line kept.

        Parameters
        ----------
        lines : iterable of str
            Lines of an ``ATTRIBUTION.txt`` or of another tool's product;
            empty lines and lines the standard retired (ECO-065) are skipped.

        Returns
        -------
        Attribution
            The terms lines („Regulamin <whose terms>: <address>”) as
            ``terms_notice``, the rest as ``attribution``, each once in the
            order of the standard (lines the standard does not know follow the
            known ones).
        """
        given = [line for line in lines if line and line not in _RETIRED]
        terms = [line for line in given if _is_terms(line)]
        return cls(
            _ordered(
                _attribution_order(), (line for line in given if line not in terms)
            ),
            _ordered(_TERMS_ORDER, terms),
        )

    def fields(self) -> dict[str, list[str]]:
        """
        The fields of a JSON document with these lines (Nogat DEV-20.6, DEV-20.7).

        Returns
        -------
        dict of str to list of str
            ``attribution`` and, when there are terms, ``terms_notice``; empty
            for an empty `Attribution`.
        """
        fields: dict[str, list[str]] = {}
        if self.attribution:
            fields["attribution"] = list(self.attribution)
        if self.terms_notice:
            fields["terms_notice"] = list(self.terms_notice)
        return fields


def attribution(
    *origins: Origin,
    processed: bool = True,
    period: str | None = None,
    date: str | None = None,
    release: str | None = None,
) -> Attribution:
    """
    The lines of a product made with data of the given origins.

    Parameters
    ----------
    *origins : str
        Origins of the data in the product (`origins`); none gives an empty
        `Attribution`.
    processed : bool, optional
        Whether the data were processed in any way (parsed, harmonised,
        reformatted, aggregated, used to compute a result); False only for a
        verbatim copy of a provider file.
    period, date : str or None, optional
        PIG-PIB's W: the years of the product's readings or hours (`years_text`) and
        the days of the captures its data come from (`days_text`), both or neither;
        without them W keeps the placeholders of the table, which a filled W of a
        merged product replaces.
    release : str or None, optional
        CAMELS-PL's L: the release the product's data come from (`release_line`);
        without it L keeps the placeholders of the table, which a filled L of a merged
        product replaces.

    Returns
    -------
    Attribution
        The merged lines of every origin.

    Raises
    ------
    ValueError
        If only one of ``period`` and ``date`` is given, either is not in G's form, or
        ``release`` is no release Obserwator supports.

    Examples
    --------
    >>> attribution("imgw").attribution[-1]
    'Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu Badawczego zostały przetworzone'
    >>> attribution("chmu", processed=False).terms_notice
    ()
    """
    if (period is None) != (date is None):
        raise ValueError("PIG-PIB's W needs both its period and its date")
    pig = _W if period is None or date is None else _filled_w(period, date)
    camels = _L if release is None else release_line(release)
    lines: list[str] = []
    terms: list[str] = []
    for origin in origins:
        source, extra, notice = _lines(origin)
        lines += source + extra if processed else source
        terms += notice
    filling = {_W: pig, _L: camels}
    return Attribution(
        _ordered(_attribution_order(), (filling.get(line, line) for line in lines)),
        _ordered(_TERMS_ORDER, terms),
    )


def carried(
    stored: Attribution, *origins: Origin, processed: bool = True
) -> Attribution:
    """
    The lines of a stored product, derived from the origins of its data.

    A series, catalog or analysis result keeps the lines it was written with, and
    those of a product stored before ECO-065 are partly retired (H, N, the terms
    lines before they named their terms). The lines of its data are derived anew
    from their origins; of what was stored only the attribution lines another tool
    added and the standard does not derive stay (DEV-20.6). Hydrolog's ČHMÚ line
    naming its computation, of a result stored before ECO-071, is CP (`Attribution`).
    Stored terms lines never stay: they are derived.

    Parameters
    ----------
    stored : Attribution
        The lines the stored product holds.
    *origins : {"imgw", "imgw_hydro", "pmaxtp", "chmu", "gugik", "cuzk"}
        Origins of the data in the product.
    processed : bool, optional
        Whether the data were processed (see `attribution`).

    Returns
    -------
    Attribution
        The derived lines and another tool's own attribution lines, each once in
        the order of the standard.

    Examples
    --------
    >>> old = Attribution(("Dane pochodzą z serwisu hydrologicznego IMGW-PIB "
    ...     "https://hydro.imgw.pl",), ("Regulamin: https://hydro.imgw.pl/#/regulamin",))
    >>> carried(old, "imgw") == attribution("imgw")
    True
    """
    derived = attribution(*origins, processed=processed)
    known = frozenset(_attribution_order())
    own = tuple(
        line
        for line in stored.attribution
        if line not in known and line not in _RETIRED and not _is_terms(line)
    )
    return derived | Attribution(own)


def dataset_origin(key: str, /) -> Origin:
    """
    Origin of the data of a dataset.

    Parameters
    ----------
    key : str
        Full dataset key, e.g. ``"pl.imgw.hydro_daily"``.

    Returns
    -------
    {"imgw", "imgw_hydro", "pmaxtp", "chmu"}
        The origin the adapter of the provider of the key's prefix gives
        (`ProviderAdapter.dataset_origin`): ``"pmaxtp"`` for ``pl.imgw.pmaxtp``,
        ``"imgw_hydro"`` for the station details of hydro.imgw.pl
        (``pl.imgw.hydro_details``), ``"imgw"`` for the other ``pl.imgw.*`` keys
        and ``"chmu"`` for ``cz.chmu.*``.

    Raises
    ------
    ValueError
        If the key belongs to no known provider (a program error: keys come
        from the registry).
    """
    from obserwator.datasets import providers

    prefix = key.rpartition(".")[0]
    for provider in providers():
        if provider.key_prefix == prefix:
            return provider.adapter.dataset_origin(key)
    raise ValueError(f"No attribution for the dataset {key!r}")


def dataset_origins(key: str, /) -> tuple[Origin, ...]:
    """
    Origins of the data of a dataset: its adapter's, else its inputs' or its one.

    A dataset whose data come from several origins names them through its provider's
    adapter (`ProviderAdapter.dataset_origins`: CAMELS-PL's E-OBS catchment means carry
    CAMELS-PL's lines and E-OBS's, ADR-036). A sub-daily series
    (``DatasetDescriptor.inputs``, ADR-031) holds the data of every dataset it is built
    from, so its lines are theirs: ``pl.imgw.hydro_subdaily`` has IMGW-PIB's telemetry
    (``imgw``) and hydro.imgw.pl's hours (``imgw_hydro``).

    Parameters
    ----------
    key : str
        Full dataset key, e.g. ``"pl.imgw.hydro_subdaily"``.

    Returns
    -------
    tuple of Origin
        The origins the adapter names, or those of the inputs once each, in the order
        of `ORIGINS`; for any other dataset its one `dataset_origin`.

    Raises
    ------
    ValueError
        If the key belongs to no known provider (a program error: keys come
        from the registry).
    """
    from obserwator.datasets import datasets

    descriptor = next((item for item in datasets() if item.key == key), None)
    if descriptor is not None:
        own = _adapter(descriptor.provider).dataset_origins(key)
        if own is not None:
            return own
    if descriptor is None or descriptor.inputs is None:
        return (dataset_origin(key),)
    found = {dataset_origin(item) for item in descriptor.inputs}
    return tuple(origin for origin in origins() if origin in found)


def provider_origin(provider: str, /) -> Origin:
    """
    Origin of the station and archive data of a provider.

    Parameters
    ----------
    provider : str
        Provider identifier, ``"IMGW"`` or ``"CHMU"``.

    Returns
    -------
    {"imgw", "chmu"}
        The origin of the provider's archives and station lists.

    Raises
    ------
    ValueError
        If the provider is unknown (a program error: identifiers come from the
        registry).
    """
    return _adapter(provider).origin


def border_origin(provider: str, /) -> Origin | None:
    """
    Origin of the state border a provider's station locations are checked against.

    A station catalog keeps a location only inside its provider's country (ADR-018),
    so the catalog and every product of it carry the lines of that border too.

    Parameters
    ----------
    provider : str
        Provider identifier, ``"IMGW"`` or ``"CHMU"``.

    Returns
    -------
    {"gugik", "cuzk"} or None
        ``"gugik"`` (Poland, PRG) for IMGW-PIB, ``"cuzk"`` (Czechia, RÚIAN) for ČHMÚ;
        None for a provider whose locations no border checks (Copernicus Marine's sea
        platforms, ADR-047), whose products carry no border's line.

    Raises
    ------
    ValueError
        If the provider is unknown (a program error: identifiers come from the
        registry).
    """
    border = _adapter(provider).border
    return None if border is None else _BORDER_ORIGINS[border]


def _adapter(provider: str) -> ProviderAdapter:
    """The adapter of a provider by its identifier; `ValueError` for an unknown one."""
    from obserwator.datasets import providers

    for item in providers():
        if item.id == provider:
            return item.adapter
    raise ValueError(f"No attribution for the provider {provider!r}")
