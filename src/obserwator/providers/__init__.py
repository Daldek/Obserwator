"""
Provider adapters: one module per data provider, behind one protocol (ADR-029).

``obserwator.datasets`` is the declarative registry: the providers and their datasets,
from which the command catalog, ``AGENTS.md`` and ``llms.txt`` are generated. An
adapter (`ProviderAdapter`) is what Obserwator does with one provider beyond that:
the enumeration and download of its files, its station sources and their parsers, the
parsers of its datasets, its live current data, the credential its requests need, the
attribution origins of its data, its station catalog and the hook of its captures.
`ProviderDescriptor.adapter` gives a provider's adapter.

The modules are named by country and the provider's acronym (ECO-082, ADR-028):
``pl.imgw`` (IMGW-PIB), ``cz.chmu`` (ČHMÚ), ``pl.gdanskiewody`` (Gdańskie Wody,
ADR-034), ``pl.pig`` (PIG-PIB, ADR-035), ``pl.camels`` (CAMELS-PL, ADR-036),
``xx.cmems`` (Copernicus Marine, ADR-047), ``se.smhi`` (SMHI, ADR-048), ``fi.syke``
(Syke, ADR-048), ``fi.fmi`` (FMI, ADR-048), ``dk.dmi`` (DMI, ADR-050), ``sk.shmu``
(SHMÚ, ADR-050), ``se.sgu`` (SGU, ADR-050), ``nl.knmi`` (KNMI, ADR-052),
``fr.meteofrance`` (Météo-France, ADR-052) and ``lu.meteolux`` (MeteoLux, ADR-052).
Adding a provider is one module here,
one entry in `_ADAPTERS`, its registry entries, its attribution lines and its
messages. A provider fed by files (ADR-033) needs none of them: the one
`obserwator.providers.files.FileFedAdapter` serves each provider file of
``nogat.toml``, after the packaged adapters.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from obserwator.datasets import provider_files
from obserwator.providers.base import (
    Answer,
    CheckScope,
    Kind,
    ProviderAdapter,
    SourceAction,
)
from obserwator.providers.cz.chmu import ADAPTER as _CHMU
from obserwator.providers.dk.dmi import ADAPTER as _DMI
from obserwator.providers.fi.fmi import ADAPTER as _FMI
from obserwator.providers.fi.syke import ADAPTER as _SYKE
from obserwator.providers.files import adapters as _file_adapters
from obserwator.providers.fr.meteofrance import ADAPTER as _METEOFRANCE
from obserwator.providers.lu.meteolux import ADAPTER as _METEOLUX
from obserwator.providers.nl.knmi import ADAPTER as _KNMI
from obserwator.providers.pl.camels import ADAPTER as _CAMELS
from obserwator.providers.pl.gdanskiewody import ADAPTER as _GDANSKIEWODY
from obserwator.providers.pl.imgw import ADAPTER as _IMGW
from obserwator.providers.pl.pig import ADAPTER as _PIG
from obserwator.providers.se.sgu import ADAPTER as _SGU
from obserwator.providers.se.smhi import ADAPTER as _SMHI
from obserwator.providers.sk.shmu import ADAPTER as _SHMU
from obserwator.providers.xx.cmems import ADAPTER as _CMEMS

__all__ = [
    "Answer",
    "CheckScope",
    "Kind",
    "ProviderAdapter",
    "SourceAction",
    "adapter",
]

_ADAPTERS: Mapping[str, ProviderAdapter] = MappingProxyType(
    {
        item.provider_id: item
        for item in (
            _IMGW,
            _CHMU,
            _GDANSKIEWODY,
            _PIG,
            _CAMELS,
            _CMEMS,
            _SMHI,
            _SYKE,
            _FMI,
            _DMI,
            _SHMU,
            _SGU,
            _KNMI,
            _METEOFRANCE,
            _METEOLUX,
            *_file_adapters(provider_files().files),
        )
    }
)
"""The adapter of every provider of the registry, by its id."""


def adapter(provider: str, /) -> ProviderAdapter:
    """
    Return the adapter of a provider.

    Parameters
    ----------
    provider : str
        Identifier (``"IMGW"``, ``"CHMU"``) or key prefix (``"pl.imgw"``).

    Returns
    -------
    ProviderAdapter
        The provider's adapter.

    Raises
    ------
    ObserwatorValidationError
        If the value names no provider of the registry.
    """
    from obserwator.datasets import get_provider

    return _ADAPTERS[get_provider(provider).id]
