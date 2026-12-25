"""
ČHMÚ's CAMELS-CZ, the catchments of ČHMÚ's gauges (provider ``CAMELSCHMU``, ADR-073).

A dataset of the CAMELS family (`obserwator.providers._camels`), whose one supported
release is a ZIP of Zenodo record 17769325 (`obserwator._camels_cz`): kept whole in the
raw root (``cz.camelschmu.release``), it gives the data root two daily series, the
catchment means of ERA5-Land and of ČHMÚ's own precipitation and temperature, and the
catalog of its attributes (``cz.camelschmu.attributes``), which joins ČHMÚ's stations
(`joins`). The release names a gauge by a code of its own; its ČHMÚ station comes from
the attribute table of the catchments' shapefile (`station_codes`). The release's
``streamflow`` is ČHMÚ's daily discharge over the catchment's area, which
``cz.chmu.hydro_daily`` holds, so no series of it is built.

Only a deployment that turns the provider on serves any of it (`served_by_default`): the
licence file in the ZIP says CC BY-NC 4.0, the record CC BY 4.0, and the stricter governs.

Lines (ADR-012, `obserwator.attribution`): LC, the dataset's citation, and LCP on every
product; EL, the credit of ERA5-Land, on its series, on the attributes (the climate
indices are computed from it) and on the release; ČHMÚ's C and CP on its forcing, on the
attributes (the gauges and the boundaries are its) and on the release.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar
from zipfile import ZipFile

from obserwator._borders import CZECHIA
from obserwator._camels import CamelsData, Release
from obserwator._camels_cz import CAMELS_CZ
from obserwator._parsing.camels import (
    Layout,
    Reads,
    layout,
    layout_error,
    read_attributes,
)
from obserwator._parsing.camels_cz import (
    FORCING_CHMU,
    FORCING_ERA5_LAND,
    SERIES,
    station_codes,
)
from obserwator.messages import Message, message
from obserwator.providers._camels import CamelsFamilyAdapter, Groups
from obserwator.store.catalog import _current_catalog, _distance_m
from obserwator.store.reader import read_catalog

if TYPE_CHECKING:
    from obserwator.attribution import Origin

__all__ = ["ADAPTER", "CamelsCzAdapter"]

PROVIDER = "CAMELSCHMU"
RELEASE = "cz.camelschmu.release"
"""The ZIP of a release, kept whole in the raw root."""
ATTRIBUTES = "cz.camelschmu.attributes"
"""The catalog: the attributes of every gauge (`obserwator.datasets.catalog_name`)."""
_FAR_M = 1000.0
"""A gauge farther than this from its station of ČHMÚ's catalog is told [m]."""
_ORIGINS: dict[str, tuple[Origin, ...]] = {
    RELEASE: ("camels_cz_chmu", "camels_cz", "era5_land"),
    FORCING_ERA5_LAND: ("camels_cz", "era5_land"),
    FORCING_CHMU: ("camels_cz_chmu", "camels_cz"),
    ATTRIBUTES: ("camels_cz_chmu", "camels_cz", "era5_land"),
}
"""The origins of each dataset and of the catalog."""


class CamelsCzAdapter(CamelsFamilyAdapter):
    """The adapter of ČHMÚ's CAMELS-CZ (ADR-073); `ADAPTER` is its one instance."""

    data: ClassVar[CamelsData] = CAMELS_CZ
    release_dataset: ClassVar[str] = RELEASE
    series: ClassVar[Mapping[str, Reads]] = SERIES
    place: ClassVar[tuple[str, str]] = ("other", "area")
    provider_id = PROVIDER
    origin: Origin = "camels_cz"
    origins: tuple[Origin, ...] = ("camels_cz", "camels_cz_chmu", "era5_land")
    border = CZECHIA
    station_sources = (RELEASE, RELEASE, RELEASE, RELEASE)
    large = frozenset({RELEASE})
    served_by_default = False
    joins = "CHMU"

    def dataset_origins(self, key: str, /) -> tuple[Origin, ...] | None:
        """CAMELS-CZ's own with ČHMÚ's or ERA5-Land's, by what a dataset derives from."""
        return _ORIGINS.get(key)

    def refusal(self, version: str, /) -> Message:
        """The older records: no files, or no ZIP."""
        return message(
            "camels.release_refused_cz",
            version=version,
            supported=self.data.supported,
        )

    def newer(self, payload: Any, /) -> tuple[str, str] | None:
        """A record above every supported one: the publisher labels no version."""
        record = int(payload["id"])
        if record <= int(self.data.newest().record):
            return None
        return str(record), str(record)

    def _codes(
        self, stored: ZipFile, found: Layout
    ) -> tuple[Mapping[str, str], list[str]]:
        """The WIGOS code of each gauge, and the gauges left out (`station_codes`)."""
        assert found.code_table is not None
        return station_codes(stored.read(found.code_table), filename=found.code_table)

    def layout_of(self, stored: ZipFile, item: Release, /) -> Layout:
        """The members of the release's ZIP, each ČHMÚ station's gauge by its WIGOS code."""
        found = layout(stored.namelist(), data=self.data, item=item)
        codes, others = self._codes(stored, found)
        if any(set(files) != {*codes, *others} for files in found.series.values()):
            raise layout_error(
                self.data,
                item,
                message("camels.bad_code_table", member=found.code_table),
            )
        return Layout(
            {
                kind: {codes[gauge]: files[gauge] for gauge in codes}
                for kind, files in found.series.items()
            },
            found.attributes,
            found.code_table,
        )

    def gauges_of(
        self, stored: ZipFile, item: Release, /
    ) -> tuple[dict[str, Groups], list[str]]:
        """
        The attributes of each gauge by its WIGOS code.

        A gauge without a code in the release (attributes only), or whose station is
        another gauge's, is left out and named among the problems.
        """
        found = layout(stored.namelist(), data=self.data, item=item)
        codes, others = self._codes(stored, found)
        named = read_attributes(stored, found, data=self.data)
        problems: list[str] = [
            message("camels.gauge_of_other_station", gauge=gauge) for gauge in others
        ]
        problems += [
            message("camels.gauge_without_code", gauge=gauge)
            for gauge in named
            if gauge not in codes and gauge not in others
        ]
        gauges = {codes[gauge]: named[gauge] for gauge in named if gauge in codes}
        return {code: gauges[code] for code in sorted(gauges)}, problems

    def host_problems(
        self, root: Path, features: Sequence[dict[str, Any]], /
    ) -> list[str]:
        """
        The gauges ČHMÚ's current catalog lacks or places elsewhere.

        Nothing is compared while the data root holds no catalog of ČHMÚ. A gauge the
        catalog lacks stays in this one and joins no station.
        """
        current = _current_catalog(root, "CHMU")
        if current is None:
            return []
        points = {item.station_code: item.geometry for item in read_catalog(current[0])}
        problems: list[str] = []
        for feature in features:
            code = feature["id"]
            if code not in points:
                problems.append(message("camels.gauge_not_in_catalog", code=code))
                continue
            theirs, own = points[code], feature["geometry"]
            if theirs is None or own is None:
                continue
            lon, lat = own["coordinates"]
            distance = _distance_m((lon, lat), theirs)
            if distance > _FAR_M:
                problems.append(
                    message(
                        "camels.gauge_far",
                        code=code,
                        distance=f"{distance / 1000:.1f}",
                    )
                )
        return problems


ADAPTER = CamelsCzAdapter()
"""The adapter of the provider ``CAMELSCHMU``."""
