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

import hashlib
import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from datetime import date
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import IO, TYPE_CHECKING, Any, Literal
from zipfile import BadZipFile, ZipFile

import httpx

from obserwator import _camels
from obserwator._borders import POLAND
from obserwator._parsing.camels import (
    FORCING_EOBS,
    FORCING_G2DC,
    SERIES,
    SIMULATIONS,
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
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.messages import message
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
    from obserwator.attribution import Origin
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport

__all__ = ["ADAPTER", "CamelsAdapter"]

PROVIDER = "CAMELS"
RELEASE = "pl.camels.release"
"""The ZIP of a release, kept whole in the raw root."""
ATTRIBUTES = "pl.camels.attributes"
"""The CAMELS catalog: the attributes of every gauge (`obserwator.datasets.catalog_name`)."""
_SOURCE = "camels_release"
"""The name of the catalog's one source, the release's ZIP."""
_RELEASE_PATH = re.compile(r"api/records/([0-9]+)/files/([^/]+\.zip)")
_TOPOGRAPHY = "topographic_glo30"
"""The attribute file naming each gauge, its river, its location and its area."""
_CHUNK = 1024 * 1024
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


def _supported() -> str:
    """The supported releases, oldest first, for a refusal."""
    return ", ".join(item.version for item in _camels.RELEASES)


def _version_key(version: str) -> tuple[int, ...] | None:
    """A version's numbers for an order (``2.10.0`` after ``2.9.0``); None for no version."""
    parts = version.split(".")
    return (
        tuple(int(part) for part in parts) if all(p.isdigit() for p in parts) else None
    )


def _file(descriptor: DatasetDescriptor, item: _camels.Release) -> ArchiveFile:
    """The ArchiveFile of a release's ZIP."""
    return ArchiveFile(
        descriptor.key, item.server_path, item.url, None, None, None, "none", None, None
    )


def _known(archive: ArchiveFile) -> _camels.Release:
    """
    The supported release a file is.

    Raises
    ------
    ObserwatorValidationError
        For a file of no supported release (``details.reason`` ``unknown_release``).
    """
    item = _camels.release_of_path(archive.server_path)
    if item is None:
        matched = _RELEASE_PATH.fullmatch(archive.server_path)
        record = matched[1] if matched else archive.server_path
        raise ObserwatorValidationError(
            message("camels.release_unknown", version=record, supported=_supported()),
            details={"option": "release", "value": record, "reason": "unknown_release"},
            hint=message("camels.release_hint", supported=_supported()),
        )
    return item


def _rank(archive: ArchiveFile) -> int:
    """The place of a file's release among the supported ones; -1 for none."""
    item = _camels.release_of_path(archive.server_path)
    return -1 if item is None else _camels.RELEASES.index(item)


def held_release(raw: Path, /) -> tuple[_camels.Release, Path, dict[str, Any]] | None:
    """
    The newest supported release the raw root holds, with its current stored version.

    Parameters
    ----------
    raw : pathlib.Path
        The raw root.

    Returns
    -------
    tuple of (Release, Path, dict) or None
        The release, the path of its stored ZIP and its sidecar; None when the raw root
        holds no supported release.
    """
    descriptor = get_dataset(RELEASE)
    for item in reversed(_camels.RELEASES):
        current = _current_archive(raw, _file(descriptor, item))
        if current is not None:
            return item, current[0], current[1]
    return None


def _no_release(raw: Path) -> ObserwatorStoreError:
    """``not_found`` (``missing_source``): the raw root holds no supported release."""
    return ObserwatorStoreError(
        message("camels.no_release_held", root=raw, version=_camels.newest().version),
        code="not_found",
        details={"reason": "missing_source", "datasets": [RELEASE]},
        hint=message("catalog.hint_sync_sources", root=raw, datasets=RELEASE),
    )


class CamelsAdapter(ProviderAdapter):
    """The adapter of CAMELS-PL (ADR-036); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "camels_pl"
    origins: tuple[Origin, ...] = ("camels_pl", "e_obs", "g2dc_pl")
    border = POLAND
    identifies = True
    station_sources = (RELEASE, RELEASE, RELEASE, RELEASE)
    kinds: tuple[Kind, ...] = ("hydro",)
    archive_suffixes = (".zip",)
    sidecar_station = False
    source_class: Literal["state", "other"] = "state"
    large = frozenset({RELEASE})
    # ADR-036 C8: the E-OBS-derived series (and the release that
    # holds them, over REST) only where a deployment turns E-OBS on.
    restricted = frozenset({RELEASE, FORCING_EOBS, SIMULATIONS})
    model_output = frozenset({SIMULATIONS})
    joins = "IMGW"

    def dataset_origins(self, key: str, /) -> tuple[Origin, ...] | None:
        """CAMELS-PL's own with E-OBS's or G2DC-PL+'s, by what a dataset derives from."""
        return _ORIGINS.get(key)

    def release(self, archive: ArchiveFile, /) -> str | None:
        """The version of the supported release a ZIP is; None for any other file."""
        item = _camels.release_of_path(archive.server_path)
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
        return (_file(descriptor, _camels.newest()),)

    def archive_release(
        self, descriptor: DatasetDescriptor, release: str, /
    ) -> tuple[ArchiveFile, ...]:
        """
        The ZIP of a supported release.

        Raises
        ------
        ObserwatorValidationError
            Option ``release``: 1.0.0 (``details.reason`` ``refused``) or a release
            Obserwator does not know (``unknown_release``), named in the text.
        """
        hint = message("camels.release_hint", supported=_supported())
        if release in _camels.REFUSED:
            raise ObserwatorValidationError(
                message(
                    "camels.release_refused",
                    version=release,
                    record=_camels.REFUSED[release],
                    supported=_supported(),
                ),
                details={"option": "release", "value": release, "reason": "refused"},
                hint=hint,
            )
        item = _camels.release(release)
        if item is None:
            raise ObserwatorValidationError(
                message(
                    "camels.release_unknown", version=release, supported=_supported()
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
        """``api/records/<record>/files/<name>.zip``: the ZIP of a release."""
        if descriptor.key != RELEASE or not _RELEASE_PATH.fullmatch(server_path):
            return None
        return ArchiveFile(
            descriptor.key,
            server_path,
            f"{_camels.ZENODO}{server_path}/content",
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
        item = _known(archive)
        size = path.stat().st_size
        if size != item.size:
            raise layout_error(
                item.version,
                item.file,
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
                    item.version,
                    item.file,
                    message(
                        "camels.layout_checksum",
                        algorithm=algorithm,
                        found=found,
                        expected=expected,
                    ),
                )
        try:
            with ZipFile(path) as stored:
                found_layout = layout(
                    stored.namelist(), version=item.version, name=item.file
                )
                check_headers(
                    stored, found_layout, version=item.version, name=item.file
                )
        except BadZipFile as exc:
            raise layout_error(
                item.version, item.file, message("camels.layout_no_zip")
            ) from exc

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
        url = f"{_camels.ZENODO}{_camels.RECORDS_PATH}/{_camels.CONCEPT_RECORD}"
        try:
            response = client.get(url, follow_redirects=True)
            response.raise_for_status()
            payload = response.json()
            version = str(payload["metadata"]["version"])
            record = str(payload["id"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            detail = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                detail = f"HTTP {exc.response.status_code}"
            return (
                Notice(
                    "warning",
                    "concept_failed",
                    message("camels.concept_failed", url=url, error=detail),
                ),
            )
        found = _version_key(version)
        newest = _version_key(_camels.newest().version)
        if found is None or newest is None or found <= newest:
            return ()
        return (
            Notice(
                "warning",
                "newer_release",
                message(
                    "camels.newer_release",
                    version=version[:40],
                    record=record[:40],
                    supported=_supported(),
                ),
            ),
        )

    # --- no station list -----------------------------------------------------------------

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """None: CAMELS-PL publishes no station list (its gauges are IMGW-PIB's)."""
        return []

    def live_urls(self, kind: Kind, /) -> list[str]:
        """None: there is no live station list."""
        return []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        Refuse: CAMELS-PL publishes no station list.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``no_station_list``): its gauges are IMGW-PIB's stations.
        """
        raise ObserwatorValidationError(
            message("datasets.provider_has_no_station_lists", provider=PROVIDER),
            details={
                "option": "provider",
                "value": PROVIDER,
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
        descriptor = get_dataset(RELEASE)
        held = held_release(raw)
        item = _camels.newest() if held is None else held[0]
        return [(_SOURCE, _file(descriptor, item))]

    def source_datasets(self) -> list[str]:
        """The release."""
        return [RELEASE]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The attributes of every gauge of the newest supported release held.

        Each gauge of the release is a feature with its name, its river, its
        catchment's area (``area_metadata``) and its location (the GLO-30
        topographic file's, checked against Poland's packaged border, else the user
        file's), and the nested object ``camels``: the release and one object per
        attribute file. Only the ZIP's central directory and its attribute files are
        read; the record of the source names the release, which fills L.
        """
        owner, user = build.provider, build.user
        user_rows, user_problems = (
            _read_locations(user[1], static=None, provider=owner)
            if user is not None
            else ({}, [])
        )
        if (report := build.stopped()) is not None:
            return report
        held = held_release(build.raw)
        if held is None:
            raise _no_release(build.raw)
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
                found = layout(stored.namelist(), version=item.version, name=item.file)
                gauges = read_attributes(stored, found)
        except (BadZipFile, OSError) as exc:
            raise layout_error(
                item.version, item.file, message("camels.layout_no_zip")
            ) from exc
        build.progress(
            1,
            "done",
            message("camels.release_source", version=item.version, file=record["file"]),
        )
        record["count"] = len(gauges)
        records: list[dict[str, Any]] = [record]
        problems: list[str] = []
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
            topography = groups.get(_TOPOGRAPHY, {})
            candidates: list[_Candidate] = []
            longitude, latitude = (
                topography.get("gauge_lon"),
                topography.get("gauge_lat"),
            )
            if longitude is not None and latitude is not None:
                candidates.append((RELEASE, longitude, latitude))
            if code in user_rows:
                candidates.append(("user", user_rows[code][0], user_rows[code][1]))
            located = _locate(code, candidates, border=POLAND, rejections=rejections)
            geometry, source, uncertainty, reason = _placement(located, candidates)
            if source is None:
                without += 1
            else:
                used[source] = used.get(source, 0) + 1
            features.append(
                _feature(
                    code,
                    groups,
                    release=item.version,
                    geometry=geometry,
                    location=(source, uncertainty, reason),
                )
            )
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
            Outside a series build of CAMELS-PL (``details.reason``
            ``needs_series``): a release holds three series and the attributes.
        ObserwatorDataError
            ``release_layout`` for a ZIP of another layout; a file of another header,
            a row of another width, a date or a number that is none.
        """
        series = None if context is None else context.series
        if archive.dataset != RELEASE or series not in SERIES:
            raise ObserwatorValidationError(
                message(
                    "camels.needs_series", name=PurePosixPath(archive.server_path).name
                ),
                details={"dataset": archive.dataset, "reason": "needs_series"},
            )
        assert series is not None and context is not None
        item = _known(archive)
        source: Path | IO[bytes] = (
            context.file if context.file is not None else BytesIO(data)
        )
        try:
            stored = ZipFile(source)
        except (BadZipFile, OSError) as exc:
            raise layout_error(
                item.version, item.file, message("camels.layout_no_zip")
            ) from exc
        with stored:
            found = layout(stored.namelist(), version=item.version, name=item.file)
            yield from series_records(stored, found, series, stations=stations)

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """The ZIP of a supported release only (one Obserwator no longer supports not)."""
        return _camels.release_of_path(archive.server_path) is not None

    def series_inputs(
        self, series: DatasetDescriptor, archives: Sequence[ArchiveFile], /
    ) -> tuple[ArchiveFile, ...]:
        """The newest supported release held: a series comes from one release."""
        known = [archive for archive in archives if _rank(archive) >= 0]
        return (max(known, key=_rank),) if known else ()


def _feature(
    code: str,
    groups: dict[str, dict[str, float | str | None]],
    *,
    release: str,
    geometry: dict[str, Any] | None,
    location: tuple[str | None, float | None, str | None],
) -> dict[str, Any]:
    """A gauge of the catalog: a station's properties, then its nested attributes."""
    topography = groups.get(_TOPOGRAPHY, {})
    name, river = topography.get("gauge_name"), topography.get("water_body_name")
    area = topography.get("area_metadata")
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
        # Whether IMGW-PIB still runs the gauge is told by IMGW-PIB's catalog.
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


ADAPTER = CamelsAdapter()
"""The adapter of the provider ``CAMELS``."""
