"""
CAMELS-PL, the catchment data set of 869 IMGW-PIB gauges (provider ``CAMELS``, ADR-036).

CAMELS-PL publishes each release as one ZIP on Zenodo (`obserwator._camels`): the
daily catchment means of E-OBS and of G2DC-PL+, the LSTM and HBV simulations and the
attributes of every gauge's catchment. The raw root keeps the ZIP of a release whole,
as published (``pl.camels.release``, a dataset of `large`: ``store sync`` streams it
into the raw root and checks its length, its checksums and its layout, `verify_file`,
before anything of it is written). The newest supported release is taken by default,
another by ``--release`` (`archive_release`); 1.0.0 and every release Obserwator does
not know are refused. A check asks no listing: the ZIP's HEAD answers, and the concept
record tells a newer release than every supported one (`check_notices`), which only a
patch release adopts.

The data root gets the three daily series built from the newest supported release the
raw root holds (`series_inputs`), each read in place from the stored ZIP
(`SeriesContext.file`, `normalize`), and the CAMELS catalog (``pl.camels.attributes``,
`build_catalog`): every gauge with its location, its catchment's area and the nine
attribute files as the nested object ``camels``. The gauges are IMGW-PIB's stations
(`joins`), so the catalog adds to theirs and draws no station of its own, and there is
no station list and no live station search.

Lines (ADR-012, `obserwator.attribution`): CAMELS-PL's L naming the release, LP, and
IMGW-PIB's S, P and RD on every product; E and RE on the E-OBS series, the simulations,
the attributes and the release; D on the G2DC-PL+ series and the release
(`dataset_origins`). The E-OBS series and the simulations are under the E-OBS data
policy (`restricted`), the simulations are model output (`model_output`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, ClassVar

from obserwator._borders import POLAND
from obserwator._camels import CAMELS_PL, CamelsData
from obserwator._parsing.camels import (
    FORCING_EOBS,
    FORCING_G2DC,
    SERIES,
    SIMULATIONS,
    Reads,
)
from obserwator.messages import Message, message
from obserwator.providers._camels import CamelsFamilyAdapter

if TYPE_CHECKING:
    from obserwator.attribution import Origin

__all__ = ["ADAPTER", "CamelsAdapter"]

PROVIDER = "CAMELS"
RELEASE = "pl.camels.release"
"""The ZIP of a release, kept whole in the raw root."""
ATTRIBUTES = "pl.camels.attributes"
"""The CAMELS catalog: the attributes of every gauge (`obserwator.datasets.catalog_name`)."""
_ORIGINS: dict[str, tuple[Origin, ...]] = {
    RELEASE: ("camels_pl", "e_obs", "g2dc_pl"),
    FORCING_EOBS: ("camels_pl", "e_obs"),
    FORCING_G2DC: ("camels_pl", "g2dc_pl"),
    SIMULATIONS: ("camels_pl", "e_obs"),
    ATTRIBUTES: ("camels_pl", "e_obs"),
}
"""
The origins of each dataset and of the catalog (ADR-036 C7).

The simulations were driven by E-OBS and their Hargreaves PET is computed from it; the
climatic attributes and the runoff ratio are E-OBS-derived; the release holds all.
"""


class CamelsAdapter(CamelsFamilyAdapter):
    """The adapter of CAMELS-PL (ADR-036); `ADAPTER` is its one instance."""

    data: ClassVar[CamelsData] = CAMELS_PL
    release_dataset: ClassVar[str] = RELEASE
    series: ClassVar[Mapping[str, Reads]] = SERIES
    place: ClassVar[tuple[str, str]] = ("topographic_glo30", "area_metadata")
    provider_id = PROVIDER
    origin: Origin = "camels_pl"
    origins: tuple[Origin, ...] = ("camels_pl", "e_obs", "g2dc_pl")
    border = POLAND
    station_sources = (RELEASE, RELEASE, RELEASE, RELEASE)
    large = frozenset({RELEASE})
    # ADR-036 C8: the E-OBS-derived series (and the release that
    # holds them, over REST) only where a deployment turns E-OBS on.
    restricted = frozenset({RELEASE, FORCING_EOBS, SIMULATIONS})
    model_output = frozenset({SIMULATIONS})
    joins = "IMGW"

    def dataset_origins(self, key: str, /) -> tuple[Origin, ...] | None:
        """CAMELS-PL's own with E-OBS's or G2DC-PL+'s, by what a dataset derives from."""
        return _ORIGINS.get(key)

    def refusal(self, version: str, /) -> Message:
        """1.0.0: another layout and another licence."""
        return message(
            "camels.release_refused",
            version=version,
            record=self.data.refused[version],
            supported=self.data.supported,
        )


ADAPTER = CamelsAdapter()
"""The adapter of the provider ``CAMELS``."""
