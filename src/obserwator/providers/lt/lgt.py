"""
LGT, the Lithuanian Geological Survey (provider ``LGT``, ADR-049).

Lietuvos geologijos tarnyba prie Aplinkos ministerijos publishes the state groundwater
monitoring's daily level measurements on data.gov.lt (data set 1338, CC BY 4.0) through
the portal's Spinta API without a key (`obserwator._parsing.lgt`). A station is a point,
a borehole: LGT's ``tasko_id`` (``LGT-<tasko_id>``: ``LGT-35997``), which every row of
the point gives and which no other point shares; ``gr_nr``, the borehole's number, is
empty at two points and another number than ``tasko_id`` at thirteen (2026-12-12).
Obserwator keeps one file:

- ``lt.lgt.groundwater_levels``: the whole CSV export of the model (`EXPORT_URL`, every
  row in one answer, 25.3 MB on 2026-12-12), kept gzip-compressed (6.4 MB) as
  ``get.data.gov.lt/datasets/gov/lgt/valstybinio_pozeminio_vlm_duomenys/
  PozeminioVandensLygis.csv.gz``. It is the station source: its rows name the points
  (`parse_station_list`), LGT publishing no list of them.

The daily series ``lt.lgt.groundwater_daily`` (``depth_to_water``, ``H_asl``, ``T``) is
built from the stored export (`normalize`, `series_reads`): each day of a point a record
of the day LGT gives, an empty value ``null``.

``store check`` asks the export's address with one HEAD and compares its ``ETag`` and
``Last-Modified`` (the model's revision: the same in a HEAD and a GET, ``Cache-Control:
public, max-age=60``) with those the stored version recorded (``update_signal``
``http``): the same signal is ``current`` without a GET. ``store sync`` asks HEAD again
before it downloads, then one paced GET of the export, which must be the export
(`read_export`); a new version is written only when the bytes differ. The GET waits for
the provider's floor of 5 s after the one before (`min_spacing`), asks gzip (the portal
answers it uncompressed) and names ``obserwator/<version>``.

The provider is off in the servers (`served_by_default`) and its lines are drafts
(`obserwator.attribution.provisional`, ADR-034's mechanism): its lines and what a server
serves are the author's to decide (ADR-049). It has no station catalog yet: ``store
catalog`` refuses it (`build_catalog`).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.lgt import (
    EXPORT_URL,
    HOST,
    PROVIDER,
    daily_records,
    packed,
    parse_lgt_stations,
    read_export,
)
from obserwator.datasets import (
    LGT_EXPORT_FILE,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
)
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import (
    _GZIP,
    _IDENTIFY,
    MIN_SPACING,
    DownloadResult,
    _content_length,
    _get_async,
    _keep,
    _Pacer,
    _source_error,
)
from obserwator.messages import message
from obserwator.models import NormalizedRecord, StationListEntry
from obserwator.providers.base import CheckScope, Kind, ProviderAdapter, SeriesContext
from obserwator.variables import source_codes

if TYPE_CHECKING:
    from obserwator.attribution import Origin
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport

__all__ = ["ADAPTER", "DAILY", "LEVELS", "LgtAdapter"]

LEVELS = "lt.lgt.groundwater_levels"
"""The CSV export of the measurements (the station source)."""
DAILY = "lt.lgt.groundwater_daily"
"""The daily series of the export."""
_DIRECTORY = f"{HOST}/datasets/gov/lgt/valstybinio_pozeminio_vlm_duomenys"
_HEADERS: Mapping[str, str] = {**_GZIP, **_IDENTIFY}
"""Every request's headers: gzip, naming the library."""

# Every GET of a sync of LGT's export goes through it (ADR-049).
_PACER = _Pacer()


def _export_file() -> ArchiveFile:
    """The export, ``PozeminioVandensLygis.csv.gz``: its URL the CSV export's."""
    return ArchiveFile(
        LEVELS,
        f"{_DIRECTORY}/{LGT_EXPORT_FILE}",
        EXPORT_URL,
        None,
        None,
        None,
        "none",
        None,
        None,
    )


class LgtAdapter(ProviderAdapter):
    """The adapter of LGT (ADR-049); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "lgt"
    origins: tuple[Origin, ...] = ("lgt",)
    # No Lithuanian border is packaged: no border checks the points, each is marked
    # unchecked where a catalog holds it (ADR-049).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (LEVELS, LEVELS, LEVELS, LEVELS)
    kinds: tuple[Kind, ...] = ("groundwater",)
    # The one stored file is the export gzip-compressed.
    archive_suffixes = (".gz",)
    sidecar_station = True
    # Its lines are drafts: no server serves it (ADR-034's mechanism, ADR-049).
    served_by_default = False
    # data.gov.lt states no limit; one GET per sync, at the default floor.
    min_spacing = MIN_SPACING

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to LGT."""
        _PACER.wait(self.min_spacing, cancel)

    # --- archives --------------------------------------------------------------------

    def archive_files(
        self,
        descriptor: DatasetDescriptor,
        /,
        *,
        years: YearsArg | None,
        months: MonthsArg | None,
        params: Iterable[Literal["H", "Q", "T"]] | None,
        stations: Iterable[str] | None,
    ) -> tuple[ArchiveFile, ...]:
        """
        Refuse: LGT's one file is the export, a station source.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``station_source``): ``store sync`` keeps the
            export of ``lt.lgt.groundwater_levels``, from which the series is built.
        """
        raise ObserwatorValidationError(
            message("lgt.no_files", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "station_source",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """None: LGT has no archive dataset (its export is a station source's file)."""
        return None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``country``: LGT has no measurement dataset with files of its own."""
        return "country"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of the CSV export, kept gzip-compressed with its HTTP signal.

        The answer must be the export (`read_export`: its columns, every value of its
        form, each point's facts the same on its rows); nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the portal answers an error (``source_unavailable``).
        ObserwatorDataError
            If the file asked is no file of LGT's, or the answer is not the export.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive != _export_file():
            raise ObserwatorDataError(
                message("lgt.other_file", url=archive.url),
                details={"url": archive.url},
            )
        self._pace(cancel)
        try:
            response = client.get(archive.url, headers=_HEADERS)
            _keep(response)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, archive.url, source=self.server_name) from exc
        read_export(response.content, filename=archive.url)
        return DownloadResult(
            data=packed(response.content),
            url=str(response.url),
            etag=response.headers.get("ETag"),
            last_modified=response.headers.get("Last-Modified"),
            content_length=_content_length(response),
        )

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """The export, ``PozeminioVandensLygis.csv.gz``; None for another name or dataset."""
        if descriptor.key != LEVELS or name != LGT_EXPORT_FILE:
            return None
        return _export_file()

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The points of the export as groundwater stations; none of another kind."""
        if kind != "groundwater":
            return []
        return parse_lgt_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The CSV export, whose rows name the points."""
        return [EXPORT_URL] if kind == "groundwater" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The points of the export, asked now.

        One GET of the whole export (25.3 MB in 9 s on 2026-12-12): LGT publishes no
        list of its points.
        """
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = _fetch._get(
                url, timeout=timeout, headers=dict(_HEADERS), source=self.server_name
            )
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`."""
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = await _get_async(
                url, timeout=timeout, headers=dict(_HEADERS), source=self.server_name
            )
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """None: LGT has no station catalog yet (ADR-049)."""
        return []

    def source_datasets(self) -> list[str]:
        """None: LGT has no station catalog yet (ADR-049)."""
        return []

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        Refuse: LGT has no station catalog yet (ADR-049).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``no_catalog``): the export is stored, a catalog
            of its points is not built.
        """
        raise ObserwatorValidationError(
            message("lgt.no_catalog", provider=PROVIDER),
            details={"option": "provider", "value": PROVIDER, "reason": "no_catalog"},
        )

    # --- parsers -----------------------------------------------------------------------

    def normalize(
        self,
        archive: ArchiveFile,
        /,
        *,
        data: bytes,
        carry: dict[str, date] | None,
        stations: Collection[str] | None = None,
        skipped_months: set[date] | None = None,
        context: SeriesContext | None = None,
    ) -> Iterator[NormalizedRecord]:
        """
        The daily records of the export, read by ``lt.lgt.groundwater_daily``.

        One record per day of each point, by point and day, with ``depth_to_water``
        (``lygis_cm`` / 100), ``H_asl`` and ``T`` as published, an empty value ``null``
        (`obserwator._parsing.lgt.daily_records`); a build of some stations keeps
        theirs.

        Raises
        ------
        ObserwatorValidationError
            For a file that is not the export (``no_parser_archive``).
        ObserwatorDataError
            If the export cannot be read (`read_export`).
        """
        if archive != _export_file():
            raise ObserwatorValidationError(
                message("parsing.no_parser_archive", dataset=archive.server_path)
            )
        return daily_records(
            read_export(data, filename=archive.server_path),
            dataset=archive.dataset,
            codes=source_codes(PROVIDER, LEVELS),
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """The export."""
        return archive.dataset == LEVELS


ADAPTER = LgtAdapter()
"""The adapter of the provider ``LGT``."""
