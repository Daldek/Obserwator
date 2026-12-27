"""
What the datasets of the CAMELS family share: an adapter over a release's ZIP (ADR-073).

A CAMELS dataset publishes the catchments of a national service's gauges: a release is
one ZIP on Zenodo with daily catchment series, one file per gauge, and attributes of
every catchment. Obserwator treats each alike (`CamelsFamilyAdapter`): the raw root keeps
the ZIP whole, as published, checked against the pinned release before anything of it is
written (`verify_file`); the data root gets the series, read in place from the stored ZIP
(`normalize`), and a catalog of the attributes (`build_catalog`), which joins the stations
of the national provider (`joins`) and draws none of its own. A check asks no listing:
the ZIP's HEAD answers, and the concept record tells a newer release than every supported
one (`check_notices`), which only a patch release adopts.

A dataset gives its releases and layout (`obserwator._camels.CamelsData`), its series and
its attribution, and overrides what it does otherwise: how it names its gauges
(`layout_of`, `gauges_of`) and its releases (`newer`, `refusal`).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from datetime import date
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import IO, TYPE_CHECKING, Any, ClassVar, Literal
from zipfile import BadZipFile, ZipFile

import httpx

from obserwator._camels import RECORDS_PATH, ZENODO, CamelsData, Release
from obserwator._parsing.camels import (
    Layout,
    Reads,
    check_headers,
    layout,
    layout_error,
    read_attributes,
    series_records,
)
from obserwator.datasets import (
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    get_dataset,
)
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.messages import Message, message
from obserwator.models import NormalizedRecord, StationListEntry
from obserwator.providers.base import CheckScope, Kind, ProviderAdapter, SeriesContext
from obserwator.store.catalog import (
    _Candidate,
    _catalog_lines,
    _catalog_notices,
    _current_archive,
    _local_source,
    _locate,
    _placement,
    _read_locations,
)
from obserwator.store.types import Notice
from obserwator.store.writer import _canonical

if TYPE_CHECKING:
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport

__all__ = ["CamelsFamilyAdapter", "Groups"]

Groups = dict[str, dict[str, float | str | None]]
"""A gauge's attributes, by attribute file."""
_SOURCE = "camels_release"
"""The name of the catalog's one source, the release's ZIP."""
_RELEASE_PATH = re.compile(r"api/records/([0-9]+)/files/([^/]+\.zip)")
_CHUNK = 1024 * 1024
_PROPERTIES = (
    "station_code",
    "kind",
    "meteo_kind",
    "name",
    "river",
    "hydrographic_code",
    "river_order",
    "location_source",
    "location_uncertainty_m",
    "location_missing_reason",
    "active",
    "established_year",
    "gauge_zero_m",
    "gauge_zero_datum",
    "gauge_zero_vertical_crs",
    "river_km",
    "catchment_area_km2",
    "elevation_m",
    "camels",
)
"""The properties of a gauge of the catalog, in order: a station's, then ``camels``."""


def _version_key(version: str) -> tuple[int, ...] | None:
    """A version's numbers for an order (``2.10.0`` after ``2.9.0``); None for no version."""
    parts = version.split(".")
    return (
        tuple(int(part) for part in parts) if all(p.isdigit() for p in parts) else None
    )


def _file(descriptor: DatasetDescriptor, item: Release) -> ArchiveFile:
    """The ArchiveFile of a release's ZIP."""
    return ArchiveFile(
        descriptor.key, item.server_path, item.url, None, None, None, "none", None, None
    )


class CamelsFamilyAdapter(ProviderAdapter):
    """
    The adapter of a dataset of the CAMELS family; a subclass is one dataset.

    Attributes
    ----------
    data : CamelsData
        Its releases and what the ZIP of each holds.
    release_dataset : str
        The dataset of the ZIP of a release, kept whole in the raw root.
    series : Mapping of str to tuple
        Its series datasets, each with the folder and the columns it reads.
    place : tuple of (str, str)
        The attribute file with a gauge's name and location, and its column of the area.
    """

    data: ClassVar[CamelsData]
    release_dataset: ClassVar[str]
    series: ClassVar[Mapping[str, Reads]]
    place: ClassVar[tuple[str, str]]
    kinds: tuple[Kind, ...] = ("hydro",)
    archive_suffixes = (".zip",)
    sidecar_station = False
    source_class: Literal["state", "other"] = "state"

    # --- what a dataset of the family says of itself ------------------------------------

    def refusal(self, version: str, /) -> Message:
        """Why a known release (`CamelsData.refused`) is refused."""
        raise NotImplementedError

    def newer(self, payload: Any, /) -> tuple[str, str] | None:
        """
        The version and record of a newer release than every supported one.

        ``payload`` is the concept record's answer, which is the newest release Zenodo
        holds; None when it is a supported one.
        """
        version = str(payload["metadata"]["version"])
        record = str(payload["id"])
        found = _version_key(version)
        newest = _version_key(self.data.newest().version)
        if found is None or newest is None or found <= newest:
            return None
        return version, record

    def layout_of(self, stored: ZipFile, item: Release, /) -> Layout:
        """The members of a release's ZIP, each gauge by its provider's code."""
        return layout(stored.namelist(), data=self.data, item=item)

    def gauges_of(
        self, stored: ZipFile, item: Release, /
    ) -> tuple[dict[str, Groups], list[str]]:
        """The attributes of each gauge by its provider's code, and the problems found."""
        found = self.layout_of(stored, item)
        return read_attributes(stored, found, data=self.data), []

    def host_problems(
        self, root: Path, features: Sequence[dict[str, Any]], /
    ) -> list[str]:
        """What differs between the gauges and the current catalog of `joins`; none here."""
        return []

    # --- the releases ------------------------------------------------------------------

    def held_release(self, raw: Path, /) -> tuple[Release, Path, dict[str, Any]] | None:
        """
        The newest supported release the raw root holds, with its current stored version.

        Parameters
        ----------
        raw : pathlib.Path
            The raw root.

        Returns
        -------
        tuple of (Release, Path, dict) or None
            The release, the path of its stored ZIP and its sidecar; None when the raw
            root holds no supported release.
        """
        descriptor = get_dataset(self.release_dataset)
        for item in reversed(self.data.releases()):
            current = _current_archive(raw, _file(descriptor, item))
            if current is not None:
                return item, current[0], current[1]
        return None

    def _no_release(self, raw: Path) -> ObserwatorStoreError:
        """``not_found`` (``missing_source``): the raw root holds no supported release."""
        return ObserwatorStoreError(
            message(
                "camels.no_release_held",
                data=self.data.name,
                dataset=self.release_dataset,
                root=raw,
                version=self.data.newest().version,
            ),
            code="not_found",
            details={"reason": "missing_source", "datasets": [self.release_dataset]},
            hint=message(
                "catalog.hint_sync_sources", root=raw, datasets=self.release_dataset
            ),
        )

    def _no_zip(self, item: Release) -> ObserwatorDataError:
        """``release_layout``: the file is no ZIP."""
        return layout_error(self.data, item, message("camels.layout_no_zip"))

    def _known(self, archive: ArchiveFile) -> Release:
        """
        The supported release a file is.

        Raises
        ------
        ObserwatorValidationError
            For a file of no supported release (``details.reason`` ``unknown_release``).
        """
        item = self.data.release_of_path(archive.server_path)
        if item is None:
            matched = _RELEASE_PATH.fullmatch(archive.server_path)
            record = matched[1] if matched else archive.server_path
            supported = self.data.supported
            raise ObserwatorValidationError(
                message(
                    "camels.release_unknown",
                    data=self.data.name,
                    version=record,
                    supported=supported,
                ),
                details={
                    "option": "release",
                    "value": record,
                    "reason": "unknown_release",
                },
                hint=message("camels.release_hint", supported=supported),
            )
        return item

    def _rank(self, archive: ArchiveFile) -> int:
        """The place of a file's release among the supported ones; -1 for none."""
        item = self.data.release_of_path(archive.server_path)
        return -1 if item is None else self.data.releases().index(item)

    def release(self, archive: ArchiveFile, /) -> str | None:
        """The version of the supported release a ZIP is; None for any other file."""
        item = self.data.release_of_path(archive.server_path)
        return None if item is None else item.version

    # --- the release's ZIP -------------------------------------------------------------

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
        The ZIP of the newest supported release (``--release`` names another).

        Raises
        ------
        ObserwatorValidationError
            For ``years``, ``months``, ``params`` or ``stations``: a release is one
            ZIP of every gauge.
        """
        for option, value in (
            ("years", years),
            ("months", months),
            ("params", params),
            ("stations", stations),
        ):
            if value is not None:
                raise ObserwatorValidationError(
                    message("camels.no_option", option=option, key=descriptor.key),
                    details={"option": option, "reason": "release"},
                )
        return (_file(descriptor, self.data.newest()),)

    def archive_release(
        self, descriptor: DatasetDescriptor, release: str, /
    ) -> tuple[ArchiveFile, ...]:
        """
        The ZIP of a supported release.

        Raises
        ------
        ObserwatorValidationError
            Option ``release``: a known release Obserwator refuses (``details.reason``
            ``refused``) or one it does not know (``unknown_release``), named in the text.
        """
        hint = message("camels.release_hint", supported=self.data.supported)
        if release in self.data.refused:
            raise ObserwatorValidationError(
                self.refusal(release),
                details={"option": "release", "value": release, "reason": "refused"},
                hint=hint,
            )
        item = self.data.release(release)
        if item is None:
            raise ObserwatorValidationError(
                message(
                    "camels.release_unknown",
                    data=self.data.name,
                    version=release,
                    supported=self.data.supported,
                ),
                details={
                    "option": "release",
                    "value": release,
                    "reason": "unknown_release",
                },
                hint=hint,
            )
        return (_file(descriptor, item),)

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``api/records/<record>/files/<name>.zip``: the ZIP of a release, by its name."""
        matched = _RELEASE_PATH.fullmatch(server_path)
        if (
            descriptor.key != self.release_dataset
            or matched is None
            or not self.data.file.fullmatch(matched[2])
        ):
            return None
        return ArchiveFile(
            descriptor.key,
            server_path,
            f"{ZENODO}{server_path}/content",
            None,
            None,
            None,
            "none",
            None,
            None,
        )

    def verify_file(self, archive: ArchiveFile, path: Path, /) -> None:
        """
        The ZIP's length, MD5 and SHA-256 (where pinned), then its layout and headers.

        Raises
        ------
        ObserwatorValidationError
            For a file of no supported release.
        ObserwatorDataError
            ``release_layout`` naming the release: another length or checksum than
            the release's, no ZIP, a member missing or doubled, or another header.
        """
        item = self._known(archive)
        size = path.stat().st_size
        if size != item.size:
            raise layout_error(
                self.data,
                item,
                message("camels.layout_size", size=size, expected=item.size),
            )
        md5 = hashlib.md5(usedforsecurity=False)
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(_CHUNK), b""):
                md5.update(chunk)
                if item.sha256 is not None:
                    sha.update(chunk)
        sums = [("MD5", md5.hexdigest(), item.md5)]
        if item.sha256 is not None:
            sums.append(("SHA-256", sha.hexdigest(), item.sha256))
        for algorithm, found, expected in sums:
            if found != expected:
                raise layout_error(
                    self.data,
                    item,
                    message(
                        "camels.layout_checksum",
                        algorithm=algorithm,
                        found=found,
                        expected=expected,
                    ),
                )
        try:
            with ZipFile(path) as stored:
                check_headers(
                    stored, self.layout_of(stored, item), data=self.data, item=item
                )
        except BadZipFile as exc:
            raise self._no_zip(item) from exc

    # --- the store's checks ------------------------------------------------------------

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``release``: the ZIP of a release, checked by HEAD without a listing."""
        return "release"

    def check_notices(
        self, descriptor: DatasetDescriptor, /, *, client: httpx.Client
    ) -> tuple[Notice, ...]:
        """
        A newer release than every supported one, from the concept record.

        Returns
        -------
        tuple of Notice
            ``newer_release`` (warning) when Zenodo names a release newer than the
            newest supported; ``concept_failed`` (warning) when the record cannot be
            read; none otherwise.
        """
        url = f"{ZENODO}{RECORDS_PATH}/{self.data.concept_record}"
        try:
            response = client.get(url, follow_redirects=True)
            response.raise_for_status()
            newer = self.newer(response.json())
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            detail = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                detail = f"HTTP {exc.response.status_code}"
            return (
                Notice(
                    "warning",
                    "concept_failed",
                    message(
                        "camels.concept_failed",
                        data=self.data.name,
                        url=url,
                        error=detail,
                    ),
                ),
            )
        if newer is None:
            return ()
        version, record = newer
        return (
            Notice(
                "warning",
                "newer_release",
                message(
                    "camels.newer_release",
                    data=self.data.name,
                    version=version[:40],
                    record=record[:40],
                    supported=self.data.supported,
                ),
            ),
        )

    # --- no station list -----------------------------------------------------------------

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """None: the dataset publishes no station list (its gauges are those of `joins`)."""
        return []

    def live_urls(self, kind: Kind, /) -> list[str]:
        """None: there is no live station list."""
        return []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        Refuse: the dataset publishes no station list.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``no_station_list``): its gauges are the stations
            of the provider it `joins`.
        """
        raise ObserwatorValidationError(
            message(
                "datasets.provider_has_no_station_lists", provider=self.provider_id
            ),
            details={
                "option": "provider",
                "value": self.provider_id,
                "reason": "no_station_list",
            },
        )

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`: refused alike."""
        return self.live_stations(kind, timeout=timeout)

    # --- the catalog -------------------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The newest supported release held (the newest supported one without any)."""
        descriptor = get_dataset(self.release_dataset)
        held = self.held_release(raw)
        item = self.data.newest() if held is None else held[0]
        return [(_SOURCE, _file(descriptor, item))]

    def source_datasets(self) -> list[str]:
        """The release."""
        return [self.release_dataset]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The attributes of every gauge of the newest supported release held.

        Each gauge of the release is a feature with its name, its river, its
        catchment's area and its location (those of the attribute file `place` names,
        the location checked against the packaged `border`, else the user file's), and
        the nested object ``camels``: the release and one object per attribute file.
        Only the ZIP's central directory and its small tables are read; the record of
        the source names the release, which fills CAMELS-PL's L.
        """
        owner, user = build.provider, build.user
        user_rows, user_problems = (
            _read_locations(user[1], static=None, provider=owner)
            if user is not None
            else ({}, [])
        )
        if (report := build.stopped()) is not None:
            return report
        held = self.held_release(build.raw)
        if held is None:
            raise self._no_release(build.raw)
        item, path, meta = held
        http = meta["extra"].get("http")
        record: dict[str, Any] = {
            "source": _SOURCE,
            "url": http.get("url") if isinstance(http, dict) else None,
            "file": path.relative_to(build.raw).as_posix(),
            "fetched_at": meta["downloaded_at"],
            "sha256": meta["sha256"],
            "release": item.version,
        }
        try:
            with ZipFile(path) as stored:
                gauges, problems = self.gauges_of(stored, item)
        except (BadZipFile, OSError) as exc:
            raise self._no_zip(item) from exc
        build.progress(
            1,
            "done",
            message(
                "camels.release_source",
                data=self.data.name,
                version=item.version,
                file=record["file"],
            ),
        )
        record["count"] = len(gauges)
        records: list[dict[str, Any]] = [record]
        rejections: list[str] = []
        if user is not None:
            problems.extend(user_problems)
            records.append(
                _local_source(
                    user[1], source="user", file=user[0].name, count=len(user_rows)
                )
                | {"available": True}
            )
        if (report := build.stopped()) is not None:
            return report
        features = []
        used: dict[str, int] = {}
        without = 0
        for code, groups in gauges.items():
            place = groups.get(self.place[0], {})
            candidates: list[_Candidate] = []
            longitude, latitude = place.get("gauge_lon"), place.get("gauge_lat")
            if longitude is not None and latitude is not None:
                candidates.append((self.release_dataset, longitude, latitude))
            if code in user_rows:
                candidates.append(("user", user_rows[code][0], user_rows[code][1]))
            located = _locate(
                code, candidates, border=self.border, rejections=rejections
            )
            geometry, source, uncertainty, reason = _placement(located, candidates)
            if source is None:
                without += 1
            else:
                used[source] = used.get(source, 0) + 1
            features.append(
                self._feature(
                    code,
                    groups,
                    release=item.version,
                    geometry=geometry,
                    location=(source, uncertainty, reason),
                )
            )
        problems.extend(self.host_problems(build.root, features))
        lines = _catalog_lines(owner, used, sources=records)
        document = {"type": "FeatureCollection", "features": features, **lines.fields()}
        build.progress(6, "done", message("catalog.catalog_built", count=len(features)))
        _catalog_notices(
            build.on_notice,
            problems=problems,
            rejections=rejections,
            used=used,
            user_rows=user_rows if user is not None else None,
            series_only=[],
            without=without,
        )
        if (report := build.stopped()) is not None:
            return report
        problems.extend(rejections)
        return build.publish(
            _canonical(document),
            sources=records,
            count=len(features),
            without=without,
            from_series=0,
            problems=problems,
            lines=lines,
        )

    # --- the series --------------------------------------------------------------------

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
        The records of the series being built, read from the release's ZIP.

        The ZIP is read in place (``context.file``) or from ``data``; only the files
        of the series' folder are read, of the gauges of ``stations`` if given.

        Raises
        ------
        ObserwatorValidationError
            Outside a build of a series of the release (``details.reason``
            ``needs_series``): a release holds several series and the attributes.
        ObserwatorDataError
            ``release_layout`` for a ZIP of another layout; a file of another header,
            a row of another width, a date or a number that is none.
        """
        series = None if context is None else context.series
        if archive.dataset != self.release_dataset or series not in self.series:
            raise ObserwatorValidationError(
                message(
                    "camels.needs_series",
                    name=PurePosixPath(archive.server_path).name,
                    provider=self.provider_id,
                ),
                details={"dataset": archive.dataset, "reason": "needs_series"},
            )
        assert series is not None and context is not None
        item = self._known(archive)
        source: Path | IO[bytes] = (
            context.file if context.file is not None else BytesIO(data)
        )
        try:
            stored = ZipFile(source)
        except (BadZipFile, OSError) as exc:
            raise self._no_zip(item) from exc
        with stored:
            yield from series_records(
                stored,
                self.layout_of(stored, item),
                series,
                data=self.data,
                reads=self.series[series],
                stations=stations,
            )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """The ZIP of a supported release only (one Obserwator no longer supports not)."""
        return self.data.release_of_path(archive.server_path) is not None

    def series_inputs(
        self, series: DatasetDescriptor, archives: Sequence[ArchiveFile], /
    ) -> tuple[ArchiveFile, ...]:
        """The newest supported release held: a series comes from one release."""
        known = [archive for archive in archives if self._rank(archive) >= 0]
        return (max(known, key=self._rank),) if known else ()

    def _feature(
        self,
        code: str,
        groups: dict[str, dict[str, float | str | None]],
        *,
        release: str,
        geometry: dict[str, Any] | None,
        location: tuple[str | None, float | None, str | None],
    ) -> dict[str, Any]:
        """A gauge of the catalog: a station's properties, then its nested attributes."""
        file, area_column = self.place
        place = groups.get(file, {})
        name, river = place.get("gauge_name"), place.get("water_body_name")
        area = place.get(area_column)
        source, uncertainty, reason = location
        properties: dict[str, Any] = {
            "station_code": code,
            "kind": "hydro",
            "meteo_kind": None,
            "name": name if isinstance(name, str) else "",
            "river": river if isinstance(river, str) else None,
            "hydrographic_code": None,
            "river_order": None,
            "location_source": source,
            "location_uncertainty_m": uncertainty,
            "location_missing_reason": reason,
            # Whether the provider still runs the gauge is told by its own catalog.
            "active": None,
            "established_year": None,
            "gauge_zero_m": None,
            "gauge_zero_datum": None,
            "gauge_zero_vertical_crs": None,
            "river_km": None,
            "catchment_area_km2": area if isinstance(area, float) else None,
            "elevation_m": None,
            "camels": {"release": release, **groups},
        }
        return {
            "type": "Feature",
            "id": code,
            "geometry": geometry,
            "properties": {key: properties[key] for key in _PROPERTIES},
        }
