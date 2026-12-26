"""
CAMELS-CZ's ZIP: which ČHMÚ station each gauge is, and its two daily series (ADR-073).

The layout, the headers, the rows and the attributes are read as CAMELS-PL's are
(`obserwator._parsing.camels`). `station_codes` reads the attribute table of the
catchments' shapefile (dBASE III), which gives the station number of ČHMÚ of every
gauge; a series and an attribute carry the WIGOS code ČHMÚ's own data carry
(``0-203-1-<number>``). Two gauges of release 17769325 have one number, Žatec's
(``U4216000`` and ``24042409``, whose catchment is a tenth smaller, whose point lies
7.7 km off and whose file has five columns more): the one whose name holds the number is
the station's, the other is left out.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterator, Mapping

from obserwator._camels_cz import CAMELS_CZ, CHMU_COLUMNS, ERA5_LAND_COLUMNS
from obserwator._parsing.camels import Reads, columns_of, file_text, gauge_records
from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import NormalizedRecord

__all__ = [
    "FORCING_CHMU",
    "FORCING_ERA5_LAND",
    "SERIES",
    "parse_camels_cz_series",
    "station_codes",
]

FORCING_ERA5_LAND = "cz.camelschmu.forcing_era5land_daily"
"""The daily catchment means of ERA5-Land."""
FORCING_CHMU = "cz.camelschmu.forcing_chmu_daily"
"""The daily catchment means of ČHMÚ's precipitation and temperature, with their PET."""
SERIES: Mapping[str, Reads] = {
    dataset: (
        "daily",
        columns_of("CAMELSCHMU", dataset, [variable for variable, _, _ in columns]),
    )
    for dataset, columns in (
        (FORCING_ERA5_LAND, ERA5_LAND_COLUMNS),
        (FORCING_CHMU, CHMU_COLUMNS),
    )
}
"""Of each series dataset: the folder it reads and the column of each of its variables."""

_NUMBER = re.compile(r"[0-9]{6}")
_WIGOS = "0-203-1-"
"""ČHMÚ's hydrological stations: the issuer of their WIGOS codes."""


def _table(content: bytes) -> Iterator[dict[str, str]]:
    """The records of a dBASE III table, each cell as text; deleted ones left out."""
    count, header, width = struct.unpack_from("<IHH", content, 4)
    fields: list[tuple[str, int]] = []
    place = 32
    while content[place] != 0x0D:
        name = content[place : place + 11].split(b"\0", 1)[0].decode("ascii")
        fields.append((name, content[place + 16]))
        place += 32
    if len(content) < header + count * width:
        raise ValueError(count)
    for start in range(header, header + count * width, width):
        if content[start : start + 1] == b"*":
            continue
        place = start + 1
        row = {}
        for name, size in fields:
            row[name] = content[place : place + size].decode("utf-8").strip()
            place += size
        yield row


def station_codes(
    content: bytes, /, *, filename: str
) -> tuple[dict[str, str], list[str]]:
    """
    The ČHMÚ station of each gauge of a release.

    Parameters
    ----------
    content : bytes
        The attribute table of the catchments' shapefile (``.dbf``).
    filename : str
        Its name in error messages.

    Returns
    -------
    tuple of (dict, list of str)
        The WIGOS code of each gauge by the gauge's name in the release, and the
        gauges left out because another one is their station's.

    Raises
    ------
    ObserwatorDataError
        A table that cannot be read, or a row without a gauge or a station number.
    """
    named: dict[str, list[str]] = {}
    try:
        for row in _table(content):
            gauge = CAMELS_CZ.gauge.fullmatch(row["gauge_id"])
            if gauge is None or not _NUMBER.fullmatch(row["id"]):
                raise ValueError(row["gauge_id"])
            named.setdefault(row["id"], []).append(gauge[1])
    except (ValueError, KeyError, IndexError, struct.error) as exc:
        raise ObserwatorDataError(
            message("camels.bad_code_table", member=filename),
            details={"file": filename},
        ) from exc
    codes: dict[str, str] = {}
    left_out: list[str] = []
    for number, gauges in named.items():
        own, *others = sorted(gauges, key=lambda name: (number not in name, name))
        codes[own] = f"{_WIGOS}{number}"
        left_out.extend(others)
    return codes, left_out


def parse_camels_cz_series(
    content: bytes, /, *, filename: str, dataset: str, station: str
) -> Iterator[NormalizedRecord]:
    r"""
    Parse one gauge's daily file of a CAMELS-CZ release into the records of a series dataset.

    Parameters
    ----------
    content : bytes
        The file's bytes, UTF-8 CSV as a release publishes it
        (``camelscz_<gauge>.csv``): a row a day, the columns of both forcings.
    filename : str
        Its name in error messages.
    dataset : str
        ``cz.camelschmu.forcing_era5land_daily`` or ``cz.camelschmu.forcing_chmu_daily``.
    station : str
        The WIGOS code of the gauge's ČHMÚ station (`station_codes`).

    Yields
    ------
    NormalizedRecord
        A day of the gauge with every variable of the dataset (``missing`` for an
        empty cell).

    Raises
    ------
    ObserwatorDataError
        A header other than the release's, a row of another width, a date or a
        number that is none, or bytes that are no UTF-8.
    KeyError
        If ``dataset`` is no series dataset of CAMELS-CZ.
    """
    yield from gauge_records(
        file_text(content, filename),
        member=filename,
        dataset=dataset,
        station=station,
        data=CAMELS_CZ,
        reads=SERIES[dataset],
    )
