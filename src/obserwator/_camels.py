"""
The releases of CAMELS-PL that Obserwator knows and the layout it reads (ADR-036).

`CamelsData` describes one dataset of the CAMELS family (ADR-073): its name, its
releases and what the ZIP of a release holds. This module gives CAMELS-PL's
(`CAMELS_PL`), `obserwator._camels_cz` that of ČHMÚ's CAMELS-CZ.

CAMELS-PL (Brzezińska, Marcinkowski, Dolich, Perz, Maharjan, Piniewski, Kardel, Loritz,
Wrzesiński; Nogat ECO-086) publishes each release as one ZIP on Zenodo, under CC BY 4.0
except its catchment series derived from E-OBS, which follow the ECA&D/E-OBS data policy
(ECO-088: the licence is that of the release's record). The raw root keeps the ZIP of a
release whole, as published (`obserwator.providers.pl.camels`); the data root gets the
E-OBS and G2DC-PL+ catchment means, the simulations and the attributes built from it.
Each release's L, the citation its data description asks for (ECO-100), takes its
authors, year and title from `RELEASES`: the description is a PDF beside the ZIP in the
record, which neither the raw root nor Kartograf's sidecar keeps, so they are written
here per release, as the descriptions give them.

`RELEASES` are the releases Obserwator supports, oldest first, each pinned by the size
and the MD5 of its ZIP as its record publishes them (and its SHA-256 where the file was
read): the newest is taken by default, another by ``--release``. `REFUSED` are releases
known and refused (1.0.0: another layout under the root ``CAMELS-PL/`` and the record's
CC BY-NC 4.0). The concept record (`CONCEPT_RECORD`) answers as the newest release
Zenodo holds: a release it names that `RELEASES` does not is only told (a notice), never
adopted, since a new release enters by a patch release after its layout is checked
(ADR-036).

The members are found by their path pattern below any root folder, never by the root
(``CAMELS_PL_2.0/``, ``CAMELS_PL_2.2.0/``): the attribute files of the release,
one file per gauge of each of the three series folders (`SERIES_FILES`), each with the
header of `SERIES_HEADERS`. A ZIP whose layout differs is refused with its release
named and nothing written (`obserwator._parsing.camels.layout`). The facts were
read on 2026-11-22 and 2026-11-29 from the records and the central directories of the
ZIPs (by HTTP range requests) and from a local copy of 2.1.0, those of 2.2.0
on 2026-12-25.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from obserwator.messages.legal import CAMELS_AUTHORS, CAMELS_TITLE

__all__ = [
    "CAMELS_PL",
    "CONCEPT_DOI",
    "CONCEPT_RECORD",
    "RECORDS_PATH",
    "REFUSED",
    "RELEASES",
    "SERIES_FILES",
    "SERIES_HEADERS",
    "ZENODO",
    "AttributeFiles",
    "CamelsData",
    "Release",
    "SeriesKind",
    "release",
    "release_of_doi",
]

ZENODO = "https://zenodo.org/"
"""The base address of the releases' files (the provider's ``base_url``)."""
RECORDS_PATH = "api/records"
"""The server directory of every release below `ZENODO` (the dataset's ``server_dir``)."""
CONCEPT_RECORD = "20133182"
"""The concept record of CAMELS-PL: Zenodo answers it as its newest release."""
CONCEPT_DOI = "10.5281/zenodo.20133182"
"""The concept DOI: it names no release, so no line cites it (Nogat DEV §20, L)."""


@dataclass(frozen=True)
class Release:
    """
    One release of a dataset of the CAMELS family as its Zenodo record publishes it.

    Attributes
    ----------
    version : str
        The release, e.g. ``"2.1.0"``; its record's id where the publisher names none.
    record : str
        The Zenodo record of the release, e.g. ``"23275336"``.
    doi : str
        The release's DOI, e.g. ``"10.5281/zenodo.23275336"``: L cites it.
    published : str
        The record's publication date, ``YYYY-MM-DD``.
    file : str
        The name of the ZIP in the record, e.g. ``"CAMELS_PL_2.1.zip"``.
    size : int
        The ZIP's length [bytes] as the record publishes it.
    md5 : str
        The ZIP's MD5 as the record publishes it (its ``checksum``), lower-case hex.
    authors : str
        The authors of the citation the release asks for (CAMELS-PL's L ``<authors>``,
        „2 Citation” of its data description), in its order and form.
    year : str
        The year of that citation (L's ``<year>``).
    title : str
        The data set's title in that citation (L's ``<title>``).
    attribute_files : tuple of (str, re.Pattern)
        Its attribute files, each with its group in the catalog's ``camels`` object.
    sha256 : str or None
        The ZIP's SHA-256 where the file was read, else None (the size and the MD5
        pin it).
    """

    version: str
    record: str
    doi: str
    published: str
    file: str
    size: int
    md5: str
    authors: str
    year: str
    title: str
    attribute_files: AttributeFiles
    sha256: str | None = None

    @property
    def server_path(self) -> str:
        """The ZIP's path below `ZENODO`: ``api/records/<record>/files/<file>``."""
        return f"{RECORDS_PATH}/{self.record}/files/{self.file}"

    @property
    def url(self) -> str:
        """The address of the ZIP's bytes: the file's ``content`` in the record."""
        return f"{ZENODO}{self.server_path}/content"


SeriesKind = Literal["eobs", "g2dc", "simulations", "daily"]
"""A series folder of a release: CAMELS-PL's three, CAMELS-CZ's one (``daily``)."""


@dataclass(frozen=True)
class CamelsData:
    """
    One dataset of the CAMELS family: its releases and what the ZIP of each holds.

    Attributes
    ----------
    name : str
        The dataset in a text for a person, e.g. ``"CAMELS-PL"``.
    releases : callable
        Gives the supported releases, oldest first; the last is the default.
    refused : Mapping of str to str
        Known releases Obserwator refuses, by version, with their record.
    file : re.Pattern
        The name of a release's ZIP: every dataset of the family lies in the same server
        directory (`RECORDS_PATH`), so the name says whose a stored ZIP is.
    concept_record : str
        The concept record: Zenodo answers it as its newest release.
    gauge : re.Pattern
        The first cell of an attribute row; group 1 is the gauge as the release names it.
    series_files : Mapping of str to re.Pattern
        One file per gauge of each series folder; group 1 is the gauge.
    series_headers : Mapping of str to tuple of str
        The header of every file of a series folder.
    code_table : re.Pattern or None
        The member that gives the provider's code of each gauge, where the release names
        its gauges otherwise.
    """

    name: str
    releases: Callable[[], tuple[Release, ...]]
    refused: Mapping[str, str]
    file: re.Pattern[str]
    concept_record: str
    gauge: re.Pattern[str]
    series_files: Mapping[SeriesKind, re.Pattern[str]]
    series_headers: Mapping[SeriesKind, tuple[str, ...]]
    code_table: re.Pattern[str] | None = None

    @property
    def supported(self) -> str:
        """The supported releases, oldest first, for a refusal."""
        return ", ".join(item.version for item in self.releases())

    def newest(self) -> Release:
        """The newest supported release: the default of every command."""
        return self.releases()[-1]

    def release(self, version: str, /) -> Release | None:
        """The supported release of a version; None for a refused or unknown one."""
        return next((item for item in self.releases() if item.version == version), None)

    def release_of_path(self, server_path: str, /) -> Release | None:
        """The supported release whose ZIP a path below `ZENODO` names, else None."""
        return next(
            (item for item in self.releases() if item.server_path == server_path), None
        )


AttributeFiles = tuple[tuple[str, re.Pattern[str]], ...]
"""The attribute files of a release, each with its group in the catalog's ``camels`` object."""


def _files(*files: tuple[str, str]) -> AttributeFiles:
    """The attribute files by group and name, wherever the ZIP's root folder is."""
    return tuple(
        (group, re.compile(rf"(?:^|/){re.escape(name)}")) for group, name in files
    )


_ATTRIBUTES = _files(
    ("topographic_glo30", "CAMELS_PL_topographic_GLO_30_DEM_attributes.csv"),
    ("topographic_dem10", "CAMELS_PL_topography_10m_DEM_attributes.csv"),
    ("climatic", "CAMELS_PL_climatic_attributes.csv"),
    ("hydrologic", "CAMELS_PL_hydrologic_attributes.csv"),
    ("soil", "CAMELS_PL_soil_attributes.csv"),
    ("soil_swat", "CAMELS_PL_soil_SWAT_attributes.csv"),
    ("landcover", "CAMELS_PL_landcover_attributes.csv"),
    ("landcover_bdot10k", "CAMELS_PL_BDOT10K_land_cover_catchments.csv"),
    ("simulation_benchmark", "CAMELS_PL_simulation_benchmark.csv"),
)
"""
The nine attribute files of 2.0.0 and 2.1.0 (the data description of 2.1.0, 6.4): one row
per gauge, ``gauge_id`` first. BDOT10k's holds only the catchments wholly inside Poland
(733 of 869).
"""
_ATTRIBUTES_2_2 = (
    *_ATTRIBUTES,
    *_files(
        ("geologic", "CAMELS_PL_geologic_attributes.csv"),
        ("human_influence", "CAMELS_PL_human_influence_attributes.csv"),
    ),
)
"""The eleven of 2.2.0 (its data description, tables 11 and 12)."""


# The citation of each release is that of its data description, a PDF in its record
# beside the ZIP: 2.0.0's ``CAMELS_PL_Data_Description_v2.pdf`` (MD5
# 8356c209e9015f94cffcb911148a87da), 2.1.0's ``CAMELS_PL_Data_Description.pdf`` (MD5
# c5421c0a37325b31be531b2fd180ff8a), 2.2.0's of the same name (MD5
# a835e5f5b645e34ff2f498cbf0f7454c), „2 Citation”, read on 2026-11-30 and 2026-12-25: the
# same authors, year and title, each release its own version and DOI (Nogat DEV §20,
# ECO-100).
RELEASES: tuple[Release, ...] = (
    Release(
        version="2.0.0",
        record="23102156",
        doi="10.5281/zenodo.23102156",
        published="2026-10-07",
        file="CAMELS_PL_2.0.zip",
        size=1_654_474_228,
        md5="4167314a13cc087312b418daa1e37b36",
        authors=CAMELS_AUTHORS,
        year="2026",
        title=CAMELS_TITLE,
        attribute_files=_ATTRIBUTES,
    ),
    # 2.1.0 corrected the Hargreaves PET of 2.0.0 (ECO-086): the simulated series, the
    # benchmark and the HBV parameters differ, every other member keeps its bytes.
    Release(
        version="2.1.0",
        record="23275336",
        doi="10.5281/zenodo.23275336",
        published="2026-10-11",
        file="CAMELS_PL_2.1.zip",
        size=1_670_805_350,
        md5="05d4c1884d535c78299477ac8a00703a",
        authors=CAMELS_AUTHORS,
        year="2026",
        title=CAMELS_TITLE,
        attribute_files=_ATTRIBUTES,
        sha256="7e8425dd6e078150c98ad26ed4903a52052da1481f393a52f4ac936bbb15cf4e",
    ),
    # 2.2.0 added the geologic and human-influence attributes, three climatic and five
    # hydrologic ones; every series, boundary and other attribute file keeps its bytes.
    Release(
        version="2.2.0",
        record="24725254",
        doi="10.5281/zenodo.24725254",
        published="2026-12-01",
        file="CAMELS_PL_2.2.0.zip",
        size=1_550_532_098,
        md5="902d2fc1c360406fe86e76267dcf9c52",
        authors=CAMELS_AUTHORS,
        year="2026",
        title=CAMELS_TITLE,
        attribute_files=_ATTRIBUTES_2_2,
    ),
)
"""The supported releases, oldest first; the last is the default."""

REFUSED: dict[str, str] = {"1.0.0": "20133183"}
"""Known releases Obserwator refuses, by version, with their record."""

_GAUGE = r"([0-9]{9})"
SERIES_FILES: dict[SeriesKind, re.Pattern[str]] = {
    "eobs": re.compile(
        rf"(?:^|/)timeseries/CAMELS_PL_hydromet_timeseries_{_GAUGE}\.csv"
    ),
    "g2dc": re.compile(
        rf"(?:^|/)Supplementary_meteorologic_time_series_G2DC_PL/"
        rf"CAMELS_PL_g2dc_pl_{_GAUGE}\.csv"
    ),
    "simulations": re.compile(
        rf"(?:^|/)timeseries_simulated/CAMELS_PL_discharge_sim_{_GAUGE}\.csv"
    ),
}
"""One file per gauge of each series folder; group 1 is the gauge's IMGW-PIB code."""

SERIES_HEADERS: dict[SeriesKind, tuple[str, ...]] = {
    # The observed discharge and water level are IMGW-PIB's, which Obserwator holds
    # straight from IMGW-PIB: no series of them is built (ADR-036).
    "eobs": (
        "date",
        "discharge_vol_obs",
        "discharge_spec_obs",
        "water_level_obs",
        "precipitation_min",
        "precipitation_mean",
        "precipitation_max",
        "precipitation_stdev",
        "temperature_mean",
        "maximum_temperature_mean",
        "minimum_temperature_mean",
        "wind_speed_mean",
        "relative_humidity_mean",
        "radiation_global_mean",
        "sea_level_air_pressure_mean",
    ),
    "g2dc": (
        "time",
        "precipitation_mean",
        "precipitation_min",
        "precipitation_max",
        "precipitation_stdev",
        "minimum_temperature_mean",
        "maximum_temperature_mean",
        "relative_humidity_mean",
        "wind_speed_mean",
    ),
    "simulations": (
        "date",
        "simulation_period",
        "discharge_spec_obs",
        "discharge_vol_obs",
        "discharge_spec_sim_lstm",
        "discharge_vol_sim_lstm",
        "discharge_spec_sim_lstm_ensemble_std",
        "discharge_spec_sim_hbv",
        "discharge_vol_sim_hbv",
        "discharge_spec_sim_hbv_ensemble_std",
        "pet_hargreaves",
        "pet_penman",
    ),
}
"""The header of every file of a series folder, as the releases publish it."""

CAMELS_PL = CamelsData(
    name="CAMELS-PL",
    # Read at each call: `obserwator.testing.camels_releases` pins others for a test.
    releases=lambda: RELEASES,
    refused=REFUSED,
    file=re.compile(r"CAMELS[-_]PL[^/]*\.zip"),
    concept_record=CONCEPT_RECORD,
    gauge=re.compile(_GAUGE),
    series_files=SERIES_FILES,
    series_headers=SERIES_HEADERS,
)
"""CAMELS-PL: the gauges of its files are IMGW-PIB's codes."""


def release(version: str, /) -> Release | None:
    """
    The supported release of a version.

    Parameters
    ----------
    version : str
        A release, e.g. ``"2.1.0"``.

    Returns
    -------
    Release or None
        The release; None for a version Obserwator does not support (refused or
        unknown).
    """
    return CAMELS_PL.release(version)


def release_of_doi(doi: str, /) -> Release | None:
    """
    The supported release a DOI names: the L of standards 1.2 to 1.5 is read by it.

    Parameters
    ----------
    doi : str
        A DOI, e.g. ``"10.5281/zenodo.23275336"``.

    Returns
    -------
    Release or None
        The release whose record has that DOI; None for any other (the concept DOI
        names none).
    """
    return next((item for item in RELEASES if item.doi == doi), None)
