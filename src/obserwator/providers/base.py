"""
The interface every provider adapter implements (ADR-029).

The registry (`obserwator.datasets`) declares what a provider and its datasets are;
an adapter does what is particular to the provider: it enumerates and downloads its
files, reads its station sources, parses its datasets, names its server and the
attribution origins of its data, and builds its station catalog. The store keeps the
mechanisms (checks by HEAD, by a folder index or by a directory listing; the catalog's
location checks and publication; the series builder) and asks the adapter wherever
providers differ, so no module outside ``obserwator.providers`` and the registry
compares a provider's name.

`ProviderAdapter` is a `typing.Protocol`; the adapters of ``obserwator.providers``
subclass it explicitly to inherit the defaults of the optional members (no live current
data, no credential, no polled source; every answer of a capture dataset written to the
capture spool, ADR-030 D7).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, Protocol
from urllib.parse import unquote, urlsplit

# A station family is the registry's (``groundwater`` since ADR-032).
from obserwator.datasets import Kind

# The default floor of a provider's paced requests (`ProviderAdapter.min_spacing`).
from obserwator.fetch import MIN_SPACING

# A link of an HTML index of a folder (`ProviderAdapter.folder_names`' default).
_HREF = re.compile(r"""href\s*=\s*["']([^"'#?]+)""", re.IGNORECASE)

if TYPE_CHECKING:
    import httpx

    from obserwator._provider_files import ProviderFile
    from obserwator.attribution import Origin
    from obserwator.captures import Spooled
    from obserwator.datasets import (
        ArchiveFile,
        DatasetDescriptor,
        MonthsArg,
        ProviderCredential,
        ProviderDescriptor,
        YearsArg,
    )
    from obserwator.fetch import (
        DownloadResult,
        PacedOutcome,
        PacedRequest,
        PacedSession,
    )
    from obserwator.messages import Message
    from obserwator.models import NormalizedRecord, StationListEntry
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, Notice, NoticeHook, PlanAction

__all__ = [
    "Answer",
    "CheckScope",
    "CurrentValue",
    "Kind",
    "PolledSource",
    "ProviderAdapter",
    "SeriesContext",
    "SourceAction",
]

CheckScope = Literal[
    "country",
    "folders",
    "stations",
    "listing",
    "months",
    "publication",
    "release",
    "periods",
]
"""
How ``store sync --check`` finds and checks the files of a measurement dataset.

``country``: files enumerated offline (`ProviderAdapter.archive_files`), checked by
HEAD; ``folders``: files named in the index of each folder of the selected years
(`ProviderAdapter.folders`), checked by HEAD; ``stations``: one directory listing per
directory of the station files (`ProviderAdapter.listed_station`), which is their
signal; ``listing``: files enumerated offline and published when the provider's
listing of their directory names them (`ProviderAdapter.listing`), without any HTTP
signal: a stored file is current, as published once (IMGW-PIB's telemetry);
``months``: a station's month files gathered from an API's answers, named by the
station list the raw root holds (`ProviderAdapter.month_files`) and checked against
the clock without a request: a version downloaded once its month had settled
(`ProviderAdapter.settled`) is current, an earlier one is fetched again (the provider
``GDANSKIEWODY``, ADR-034); ``publication``: the one file a service publishes now,
named by what it holds (`ProviderAdapter.published`: PIG-PIB's readings by the
calendar month of their rows, ADR-035), without an HTTP signal: ``store sync``
downloads it and compares its content with the slot's current version; ``release``:
the one file of a published data set's release, the newest the adapter supports or the
one ``release`` names (`ProviderAdapter.archive_release`), checked by HEAD without a
listing, with the notices of `ProviderAdapter.check_notices` (CAMELS-PL, ADR-036);
``periods``: a station's files named by the station lists the raw root holds
(`ProviderAdapter.period_files`), each checked by its adapter
(`ProviderAdapter.period_status`): a stored version stays current without a request
while the adapter says so (a closed station's, or one younger than its interval), else
the change signal of its period at the source is asked and compared with the one the
version recorded; a file without a stored version is ``missing`` without a request
(SMHI, ADR-048 D7).
"""

SourceAction = tuple[Literal["current", "newer", "missing", "unverifiable"], "Message"]
"""Status and detail of an optional catalog source in a ``stations build`` plan."""


@dataclass(frozen=True)
class SeriesContext:
    """
    What a series build gives a provider's parsers beside one stored file (ADR-035).

    Attributes
    ----------
    sources : Mapping of str to bytes
        The current version of each of the provider's `ProviderAdapter.series_sources`
        in the raw root, by dataset key (PIG-PIB's points, whose ground elevation
        gives ``H_asl``); a source without a version is left out. Of a source of
        several files, the last read: see ``source_files``.
    source_files : Mapping of str to bytes
        The same files by their server paths, each file of a source of several files
        (Syke's tables ``Paikka`` and ``Lippu`` of ``fi.syke.sites``, ADR-048).
    on_notice : NoticeHook or None
        Receives the parser's warnings about what it leaves out or resolves.
    month : tuple of datetime.date or None
        Of a sub-daily series, the first and last day of the month being built:
        only its hours are wanted; None for every other series.
    state : dict
        A scratch the parser keeps across the files of one build (one month of a
        sub-daily series): PIG-PIB's rows of one point and hour read so far, so the
        later ``OBJECTID`` wins whatever capture holds it.
    series : str or None
        The key of the series being built, for a provider whose one file feeds
        several series (CAMELS-PL's release, ADR-036); None outside a build.
    file : Path or None
        The stored file itself, of a dataset of `ProviderAdapter.large` whose bytes
        the build does not read into memory (``data`` is then empty, the checksum
        verified as the file streams); None for every other file.
    """

    sources: Mapping[str, bytes] = MappingProxyType({})
    source_files: Mapping[str, bytes] = MappingProxyType({})
    on_notice: NoticeHook | None = None
    month: tuple[date, date] | None = None
    state: dict[str, Any] = field(default_factory=dict)
    series: str | None = None
    file: Path | None = None


@dataclass(frozen=True)
class Answer:
    """
    One answer of a provider's server, as it came (ADR-030 D3, ECO-084).

    What a capture keeps of a request; `ProviderAdapter.capture` receives it.

    Attributes
    ----------
    url : str
        The address asked, without any credential.
    received_at : datetime
        When the answer arrived (UTC).
    status : int
        The HTTP status of the answer.
    content : bytes
        The body as it came.
    dataset : str or None
        Key of the dataset the answer belongs to; None when it belongs to none.
    """

    url: str
    received_at: datetime
    status: int
    content: bytes
    dataset: str | None = None


@dataclass(frozen=True)
class PolledSource:
    """
    A source of current data the hourly poll asks (``current poll``, ADR-030 D9).

    Attributes
    ----------
    dataset : str
        Key of the capture dataset its answers belong to.
    url : str
        The address of its answer for every station, without any credential.
    interval : int
        How often the source changes, in seconds: the shortest spacing of two polls
        of it. The rate is a ceiling (ADR-030 D9): the deployment's timer runs at it or
        slower, and a poll asked sooner skips the source.
    """

    dataset: str
    url: str
    interval: int


@dataclass(frozen=True)
class CurrentValue:
    """
    One current value of a station as a provider's answer gives it (``current read``).

    `obserwator.current.read_current` turns it into a row of ``obserwator-current/1``
    with the provider, the variable's unit (`obserwator.variables`), its flag and the
    tier of the source (ADR-043).

    Attributes
    ----------
    station : str
        The station's code, of the provider's grammar.
    variable : str
        The id of the registry's variable.
    value : float
        The value as published.
    time : datetime.datetime
        When the provider says the value holds, UTC: a measurement's time, or the
        label of the hour or ten minutes a sum belongs to.
    period : str or None, optional
        Of a sum (precipitation): the ISO 8601 duration it covers (``PT10M``,
        ``PT1H``); None for a value of its instant.
    """

    station: str
    variable: str
    value: float
    time: datetime
    period: str | None = None


class ProviderAdapter(Protocol):
    """
    What Obserwator does with one data provider beyond its registry entry (ADR-029).

    One adapter per provider, in ``obserwator.providers.<country>.<acronym>``;
    `ProviderDescriptor.adapter` gives it. The attributes are the provider's facts the
    code acts on; the methods are its behaviour. Adapters subclass this protocol to
    inherit the defaults of the optional members: `current` (no live current data),
    `current_sources`, `current_by_station`, `current_urls` and `current_values` (no
    current values for ``current read``), `polled` (no source of the hourly poll),
    `harvested` and `watermarked` (no harvest), `live_source` (no live tail),
    `credential` (none), `capture` (the capture spool), `staged` (no interim
    capture), `large`, `restricted`, `model_output`, `dated`, `kept_once`,
    `ask_every` and `joins` (none), `publication_default` (``private``),
    `server_name`, `groups`, `border_unchecked`, `optional_sources`,
    `dataset_origin`, `dataset_origins`,
    `station_origins`, `indexed`, `index_files`, `station_key`, `archive_station`,
    `download`, `folders`, `folder_names`, `listed_station`, `listing`, `month_files`,
    `settled`, `held_period`, `before_month`, `station_file`, `optional_action`, `location_files`,
    `harvest_requests`, `live_tail`, `series_reads`, `hourly_points`, `series_read`,
    `published`, `publication_gaps`, `replaced`, `series_sources`, `capture_extra`,
    `run_file`, `harvest_answer`, `release`, `archive_release`, `verify_file`,
    `series_inputs`, `check_notices`, `period_files`, `period_status` and
    `version_extra`.

    Attributes
    ----------
    provider_id : str
        ``ProviderDescriptor.id`` of the provider.
    origin : Origin
        Attribution origin of its archives and station lists (`obserwator.attribution`).
    origins : tuple of Origin
        Every origin of its data that an instance turning the provider ``off`` drops
        (ADR-025); PMAXTP's follows the instance's ``pmaxtp`` switch instead.
    border : str or None
        The packaged border (`obserwator._borders`) its station locations are checked
        against (ADR-018); None for a provider of no country's stations, whose
        locations no state border checks (Copernicus Marine's sea platforms, ADR-047).
    border_unchecked : bool
        True for a provider of one country whose official border is not packaged yet
        (SMHI until Sweden's border exists, ADR-048 D9): with `border` None, its catalog
        checks no border and marks every station ``"border_check": "unchecked"``.
        Distinct from `border` None alone, a source of no country (Copernicus Marine),
        whose catalog marks nothing. False by default.
    server_name : str
        Its server's name in the texts of a failed request: the short name by default
        (IMGW-PIB's is ``IMGW``, as the texts of 3.0.0 named it).
    groups : frozenset of str
        Command groups of its data only (``current``, ``pmaxtp``):
        the catalog narrowed to another provider leaves them out, but for ``current
        read``, which reads the current values of every provider with
        `current_sources` (ADR-043).
    current : Mapping of str to callable
        Its live current data by source name, the sources of the GUI's view of the
        current measurements (``states``, ``hydro``, ``meteo``, ``synop``); empty
        without any.
    current_sources : Mapping of str to str
        The dataset whose answers give its current values of each kind of station
        (``current read``, ADR-043; `current_values`): a capture dataset, or Gdańskie
        Wody's month files; empty without any.
    current_by_station : frozenset of str
        The kinds of `current_sources` whose values are read for one station only:
        a read of all its stations would be too large (ČHMÚ's meteorological ``now``
        files, one of 75 to 200 kB a station); empty by default.
    polled : tuple of PolledSource
        The sources of current data the hourly poll asks (ADR-030 D9), each with
        the ceiling of its rate; empty without any.
    harvested : frozenset of str
        Capture datasets whose answers ``store sync`` asks for before it seals them:
        the night's harvest (ADR-030 D9, `harvest_requests`); empty without any.
    watermarked : frozenset of str
        Those of `harvested` asked by watermark: every row the source appended after
        the last one the raw root holds, whatever days they cover (PIG-PIB's
        ``mwp_auto``, ADR-035 W9), so a harvest of one takes no days and no stations;
        empty without any.
    live_source : str or None
        The capture dataset of the answers of `live_tail` (the GUI's live tail of a
        station's chart in „teraz”, ADR-030's step O6), whose publication state
        (`obserwator.captures.publication`) the GUI honours before it asks; None
        without a live tail.
    station_sources : tuple of str
        Keys of its station-source datasets (ADR-015): the hydro and meteo station
        lists, then the hydro and meteo station metadata.
    optional_sources : tuple of str
        Keys of station sources its catalog reads when the raw root holds them
        (IMGW-PIB: hydro.imgw.pl's station details, ADR-021; ČHMÚ: the list and the
        current metadata of its groundwater objects, ADR-032; PIG-PIB: the night's
        capture of ``mwp_auto``, whose layer 0 lists the automatic points, ADR-035).
    located_by : tuple of str
        Keys of another provider's datasets whose stored file places stations of its
        catalog (IMGW-PIB: CAMELS-PL's release, ADR-081), read when the raw root holds
        one; ``store sync`` of its own sources does not fetch them.
    kinds : tuple of str
        The station families it publishes, in `obserwator.datasets.KINDS` order: a
        live search of another family asks it nothing (``hydro`` and ``meteo`` by
        default; ČHMÚ also ``groundwater``).
    archive_suffixes : tuple of str
        File types it publishes as archives (lower case, with the dot).
    sidecar_station : bool
        Whether the sidecars of its archives name the station and the parameter
        (``request.station_code``, ``request.param``, ``extra.period.station_code``);
        IMGW-PIB's keep the layout of 3.0.0 without them.
    source_class : {"state", "other"}
        Who operates its network (ADR-034 D12 and its erratum of 2026-11-27):
        ``state``, a state service set up by statute and run by a
        state body or state research institute (the default: IMGW-PIB, ČHMÚ; PIG-PIB),
        or ``other``, every other operator (a municipal company, an office, a
        university, an operator's own network: Gdańskie Wody, every provider fed by
        files). A label of the operator, never a claim of quality.
    source_notice : Message or None
        The notice of a provider of the class ``other``, or of a state service that
        is no hydro-meteorological one (PIG-PIB): a catalog message saying that
        its data do not come from a national hydro-meteorological service and, where
        the provider says so, that they are unverified, in the provider's own words.
        Every product with its data carries it after the provider's lines
        (`obserwator.attribution`), and the GUI's station panel shows it under the
        station's tags; None for IMGW-PIB and ČHMÚ (the default).
    served_by_default : bool
        Whether the servers serve the provider when ``[obserwator.instance.providers]``
        names no state for it, and a search that names no provider asks it: True by
        default; False for a provider kept ``off`` until it is decided what it
        serves (Gdańskie Wody, ADR-034), which is then used only where named.
    min_spacing : float
        The floor of its paced requests (``store sync --pace-until``'s harvests,
        `obserwator.fetch.PacedSession`): the shortest spacing of two of them, in
        seconds, whatever the deadline (ADR-048 D7). `obserwator.fetch.MIN_SPACING`
        (5 s) by default, every provider's floor before ADR-048; a provider whose
        service allows it declares a lower one (Syke's 2 s), never below
        `obserwator.fetch.LOWEST_FLOOR` (1 s).
    provider_file : ProviderFile or None
        The provider file of a provider fed by files (ADR-033): its data come from the
        files it names, imported by ``store import``, never from a server; None for a
        provider with a server (the default).
    staged : bool
        Whether ``store import --staging-dir`` takes in the provider's interim capture:
        the answers of its services kept outside any store, run by run, before the
        release that captures them (PIG-PIB's, ADR-035 W15; `run_file`,
        `harvest_answer`); False by default.
    large : frozenset of str
        Datasets whose files are too large to hold in memory (CAMELS-PL's release, a
        ZIP of 1.7 GB, ADR-036): ``store sync`` streams them into the raw root and
        checks them (`verify_file`) before it writes, and a series build reads them in
        place (`SeriesContext.file`); empty by default.
    restricted : frozenset of str
        Datasets a server serves only where its deployment turns them on, whose terms
        allow less than the rest of the provider's data (CAMELS-PL's catchment series
        derived from E-OBS, under the E-OBS data policy: ADR-036 C8,
        `obserwator.instance.Instance.e_obs`); the CLI and the library
        read them all. Empty by default.
    model_output : frozenset of str
        Datasets whose values are a model's output, never observations (CAMELS-PL's
        simulations): every view and product says so; empty by default.
    dated : frozenset of str
        Datasets whose stored versions name in their sidecars the days they hold
        (``extra``), which a sub-daily series reads in place of `held_period`'s
        default (Copernicus Marine's records, ``extra.cmems.period``, ADR-047);
        empty by default.
    kept_once : frozenset of str
        Datasets whose files are kept once: a stored version stays current whatever
        the server's signal, so a check plans no download of it (Copernicus Marine's
        records, rewritten every month, ADR-047; ``store sync --force`` asks again);
        empty by default.
    ask_every : Mapping of str to datetime.timedelta
        Datasets of the scope ``publication`` that change seldom, each with the least
        time between two asks of its file: a check plans no download of a stored one
        whose last ask (its current version, or the newest observation of it, the
        source's same content seen again) is more recent, so a daily run asks it once
        in that time (PIG-PIB's chemistry and watch list, six days: once a week,
        ADR-056 D7; ``store sync --force`` asks again); empty by default.
    use_records : bool
        Whether a server keeps the instance's records of use of the provider's data:
        a count per dataset and UTC day of the series, files and analyses it served,
        without any address (the Copernicus Marine licence's point 2.6, Nogat
        DEV-20.14, ADR-047); False by default.
    joins : str or None
        The provider whose stations this provider's catalog describes, by their codes
        (CAMELS-PL's gauges are IMGW-PIB's stations, ADR-036): its catalog adds to
        theirs and draws no station of its own; None by default.
    """

    provider_id: str
    origin: Origin
    origins: tuple[Origin, ...]
    border: str | None
    border_unchecked: bool = False
    groups: frozenset[str] = frozenset()
    current: Mapping[str, Callable[[], Any]] = MappingProxyType({})
    current_sources: Mapping[Kind, str] = MappingProxyType({})
    current_by_station: frozenset[Kind] = frozenset()
    polled: tuple[PolledSource, ...] = ()
    harvested: frozenset[str] = frozenset()
    watermarked: frozenset[str] = frozenset()
    live_source: str | None = None
    station_sources: tuple[str, str, str, str]
    optional_sources: tuple[str, ...] = ()
    located_by: tuple[str, ...] = ()
    kinds: tuple[Kind, ...] = ("hydro", "meteo")
    archive_suffixes: tuple[str, ...]
    sidecar_station: bool
    source_class: Literal["state", "other"] = "state"
    source_notice: Message | None = None
    served_by_default: bool = True
    min_spacing: float = MIN_SPACING
    provider_file: ProviderFile | None = None
    staged: bool = False
    large: frozenset[str] = frozenset()
    restricted: frozenset[str] = frozenset()
    model_output: frozenset[str] = frozenset()
    dated: frozenset[str] = frozenset()
    kept_once: frozenset[str] = frozenset()
    ask_every: Mapping[str, timedelta] = MappingProxyType({})
    use_records: bool = False
    joins: str | None = None

    @property
    def provider(self) -> ProviderDescriptor:
        """
        The provider's registry entry.

        Returns
        -------
        ProviderDescriptor
            The descriptor of `provider_id`.
        """
        from obserwator.datasets import get_provider

        return get_provider(self.provider_id)

    @property
    def server_name(self) -> str:
        """
        The provider's server in the texts of a failed request.

        Returns
        -------
        str
            The provider's short name by default.
        """
        return self.provider.short_name

    @property
    def credential(self) -> ProviderCredential | None:
        """
        The credential the provider's requests need (ADR-034 D2); None without one.

        The registry declares it (``ProviderDescriptor.credential``); a
        request of the adapter reads the key with ``config.provider_key`` and a
        rejected key is ``config.credential_error`` (``forbidden``).

        Returns
        -------
        ProviderCredential or None
            The registry's declaration; None for IMGW-PIB and ČHMÚ.
        """
        return self.provider.credential

    # --- attribution ---------------------------------------------------------------

    def dataset_origin(self, key: str) -> Origin:
        """
        The origin of the data of one of the provider's datasets or derived keys.

        Parameters
        ----------
        key : str
            Full key with the provider's prefix (a dataset, ``<prefix>.stations``).

        Returns
        -------
        Origin
            `origin` by default.
        """
        return self.origin

    def dataset_origins(self, key: str, /) -> tuple[Origin, ...] | None:
        """
        The origins of a dataset whose data come from several sources at once.

        Parameters
        ----------
        key : str
            Full key of one of the provider's datasets.

        Returns
        -------
        tuple of Origin or None
            Every origin of the dataset's data (CAMELS-PL's E-OBS catchment means:
            CAMELS-PL's and E-OBS's, ADR-036); None by default, for the dataset's one
            origin or its inputs' (`obserwator.attribution.dataset_origins`).
        """
        return None

    def release(self, archive: ArchiveFile, /) -> str | None:
        """
        The published release a file is, whose version a product's lines name.

        Parameters
        ----------
        archive : ArchiveFile
            A file of one of the provider's datasets.

        Returns
        -------
        str or None
            The release (CAMELS-PL's ZIP: its version, which fills L, ADR-036); None by
            default, for a file that is no release.
        """
        return None

    def station_origins(
        self,
        properties: Mapping[str, object],
        *,
        location: bool = True,
        details: bool = True,
    ) -> tuple[Origin, ...]:
        """
        The origins of what a station of the provider's catalog holds beyond its data.

        The provider's origin and its border's are not included: these are the
        origins of a location or details taken from another of its services.

        Parameters
        ----------
        properties : Mapping of str to object
            The station's catalog properties.
        location : bool, optional
            Whether the station's location is shown or written.
        details : bool, optional
            Whether the station's details are shown or written.

        Returns
        -------
        tuple of Origin
            None by default.
        """
        return ()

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
        The files of an archive dataset of the provider, offline (`archive_files`).

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset of the provider with archives (not a station source).
        years, months, params, stations
            The selection of `obserwator.datasets.archive_files`.

        Returns
        -------
        tuple of ArchiveFile
            The candidates, in the provider's order.

        Raises
        ------
        ObserwatorValidationError
            If the selection does not fit the dataset.
        """
        ...

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """
        The archive of a server path of an archive dataset, offline.

        The reverse of `archive_files`: the descriptor equals the one it gives.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset of the provider with archives (not a station source).
        server_path : str
            File path relative to the provider's ``base_url``.

        Returns
        -------
        ArchiveFile or None
            None when the path is no file of the dataset.
        """
        ...

    def indexed(self, descriptor: DatasetDescriptor, /) -> bool:
        """
        Whether a dataset's files are named only in the server's index (ADR-023).

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset of the provider.

        Returns
        -------
        bool
            False by default: `archive_files` names every file.
        """
        return False

    def index_files(
        self,
        descriptor: DatasetDescriptor,
        /,
        *,
        years: YearsArg | None,
        params: Iterable[Literal["H", "Q", "T"]] | None,
        stations: Iterable[str] | None,
        index: bool,
        timeout: float,
    ) -> tuple[ArchiveFile, ...]:
        """
        The files the server's index names for a selection of an `indexed` dataset.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset for which `indexed` is True.
        years, params, stations
            The selection of `obserwator.datasets.archive_files`.
        index : bool
            Whether the index may be read; without it the selection is only checked
            and no file is returned.
        timeout : float
            Request timeout in seconds.

        Returns
        -------
        tuple of ArchiveFile
            The files in the index's order.

        Raises
        ------
        ValueError
            For a dataset the server does not name (the default: every one).
        """
        raise ValueError(
            f"{descriptor.key}: {self.provider_id} names its files offline"
        )

    def station_key(self, code: str, /) -> str:
        """
        What the provider's per-station archives name a station by.

        Parameters
        ----------
        code : str
            A station code of the provider.

        Returns
        -------
        str
            The code itself by default.
        """
        return code

    def archive_station(self, archive: ArchiveFile, /) -> str | None:
        """
        The station one archive holds, as `station_key` gives it; None for many.

        Parameters
        ----------
        archive : ArchiveFile
            A file of one of the provider's datasets.

        Returns
        -------
        str or None
            ``archive.station_code`` by default.
        """
        return archive.station_code

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        GET one file for a store version (``store sync``).

        By default one GET of the file's address through ``client``, whose bytes
        must form a ZIP archive when the name says so.

        Parameters
        ----------
        archive : ArchiveFile
            A file of one of the provider's datasets.
        client : httpx.Client or None
            The client of the sync; None only for a file of the whole country.
        cancel : callable or None
            Polled between the requests of a file gathered from many answers.

        Returns
        -------
        DownloadResult
            The bytes with the HTTP signals of the answer.

        Raises
        ------
        ObserwatorConnectionError
            If the download fails (``source_unavailable``).
        ObserwatorDataError
            If the bytes are not what the file's name promises.
        ObserwatorCancelledError
            If ``cancel`` stops the requests.
        """
        from obserwator.fetch import _archive_response, _zipped

        assert client is not None
        return _archive_response(
            client,
            archive.url,
            source=self.provider.short_name,
            zipped=_zipped(archive),
        )

    def archive_release(
        self, descriptor: DatasetDescriptor, release: str, /
    ) -> tuple[ArchiveFile, ...]:
        """
        The files of a dataset as one of its releases publishes them (``--release``).

        Called for a dataset of the time unit ``release`` only: `archive_files` of the
        registry refuses the option for any other.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset of the provider of the time unit ``release``.
        release : str
            The release asked.

        Returns
        -------
        tuple of ArchiveFile
            The release's files (CAMELS-PL: its ZIP, ADR-036); none by default.

        Raises
        ------
        ObserwatorValidationError
            Option ``release``: a release the adapter refuses or does not know.
        """
        return ()

    def verify_file(self, archive: ArchiveFile, path: Path, /) -> None:
        """
        Check a downloaded file before anything of it is written.

        Parameters
        ----------
        archive : ArchiveFile
            The file asked.
        path : Path
            Its bytes, streamed into a staging file.

        Raises
        ------
        ObserwatorDataError
            If the bytes are not the file asked (CAMELS-PL: a ZIP of another length,
            checksum or layout than the release's, ``release_layout``, ADR-036);
            nothing by default.
        """
        return None

    # --- the store's checks ------------------------------------------------------

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """
        How ``store sync --check`` finds and checks the files of a measurement dataset.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset of the provider with archives.

        Returns
        -------
        CheckScope
            ``country``, ``folders`` or ``stations``.
        """
        ...

    def check_notices(
        self, descriptor: DatasetDescriptor, /, *, client: httpx.Client
    ) -> tuple[Notice, ...]:
        """
        What a check of a dataset of the scope ``release`` tells beside its files.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset of the provider of the scope ``release``.
        client : httpx.Client
            The client of the check.

        Returns
        -------
        tuple of Notice
            CAMELS-PL: a newer release than every one the adapter supports
            (``newer_release``, from its concept record, ADR-036); none by default.
        """
        return ()

    def folders(
        self,
        descriptor: DatasetDescriptor,
        years: Iterable[int],
        /,
        *,
        months: MonthsArg | None = None,
        today: date | None = None,
    ) -> list[str]:
        """
        Server directories of the selected years of a dataset in folders, by year.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``folders``.
        years : iterable of int
            The selected years (none for a dataset whose files have no year).
        months : MonthsArg or None, optional
            The selected months of each year, for a provider whose folders are
            months or days (Copernicus Marine, ADR-047); None for every one.
        today : datetime.date or None, optional
            Today (UTC), the last day a folder may be of; None for the clock's.

        Returns
        -------
        list of str
            The folders, each once, in the order of the years.

        Raises
        ------
        ValueError
            For a dataset that is not in folders (the default: every one).
        """
        raise ValueError(
            f"{descriptor.key}: no dataset of {self.provider_id} in folders"
        )

    def folder_names(
        self, descriptor: DatasetDescriptor, directory: str, /, *, client: httpx.Client
    ) -> set[str] | None:
        """
        The file names the index of one folder of `folders` publishes.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``folders``.
        directory : str
            One of its folders, relative to the provider's base address.
        client : httpx.Client
            The client of the check.

        Returns
        -------
        set of str or None
            The names; None when the folder is not published. By default the links of
            the folder's HTML index (IMGW-PIB's synop folders); Copernicus Marine's
            are S3's listing (ADR-047).

        Raises
        ------
        httpx.HTTPError
            If the index cannot be read.
        """
        response = client.get(f"{self.provider.base_url}{directory}/")
        if response.status_code in (404, 410):
            return None
        response.raise_for_status()
        return {
            PurePosixPath(unquote(urlsplit(href).path)).name
            for href in _HREF.findall(response.text)
        }

    def listed_station(self, descriptor: DatasetDescriptor, name: str, /) -> str | None:
        """
        The station a name of a directory listing is a file of, by the dataset's grammar.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``stations``.
        name : str
            A file name of the listing.

        Returns
        -------
        str or None
            The station code; None for a name of no file of the dataset.

        Raises
        ------
        ValueError
            For a dataset without per-station listings (the default: every one).
        """
        raise ValueError(f"{descriptor.key}: no per-station listing of {name}")

    def listing(
        self, descriptor: DatasetDescriptor, directory: str, /, *, client: httpx.Client
    ) -> set[str] | None:
        """
        The file names the provider's listing publishes in a directory of a dataset.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``listing``.
        directory : str
            A directory of its files, relative to the dataset's base URL.
        client : httpx.Client
            The client of the check.

        Returns
        -------
        set of str or None
            The names; None when the directory is not published.

        Raises
        ------
        httpx.HTTPError
            If the listing cannot be read.
        ValueError
            For a dataset without such a listing (the default: every one).
        """
        raise ValueError(f"{descriptor.key}: no listing of {directory}")

    def month_files(
        self,
        descriptor: DatasetDescriptor,
        raw: Path,
        /,
        *,
        years: YearsArg,
        months: MonthsArg | None,
        stations: Iterable[str] | None,
        today: date,
    ) -> tuple[tuple[ArchiveFile, ...], tuple[PlanAction, ...]]:
        """
        The month files of a selection of a dataset checked by ``months``.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``months``.
        raw : pathlib.Path
            The raw root, whose station list names the stations and what they measure.
        years : YearsArg
            The selected years.
        months : MonthsArg or None
            The selected months of each year; None for every one.
        stations : iterable of str or None
            The selected stations; None for every one of the stored list.
        today : datetime.date
            Today (UTC): a month that has not begun is no file.

        Returns
        -------
        tuple
            The files, and the ``store sync`` actions of what cannot be named (a
            station the stored list does not hold).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) without the station list in the raw
            root.
        ValueError
            For a dataset not checked by months (the default: every one).
        """
        raise ValueError(f"{descriptor.key}: {self.provider_id} has no month files")

    def settled(self, archive: ArchiveFile, /) -> datetime:
        """
        When a version of a month file stops changing: a later download is current.

        Parameters
        ----------
        archive : ArchiveFile
            A file of `month_files`.

        Returns
        -------
        datetime.datetime
            The time (UTC) from which a stored version is final.

        Raises
        ------
        ValueError
            For a file not checked by months (the default: every one).
        """
        raise ValueError(f"{archive.dataset}: {self.provider_id} has no month files")

    def held_period(
        self, archive: ArchiveFile, /, meta: Mapping[str, Any] | None = None
    ) -> tuple[date, date]:
        """
        The first and last UTC day whose hours a file of the provider may hold.

        A sub-daily series reads a file for each month of these days (ADR-031).

        Parameters
        ----------
        archive : ArchiveFile
            A dated file of one of the provider's datasets.
        meta : Mapping or None, optional
            The sidecar of its current version, for a dataset of `dated`; None for
            every other.

        Returns
        -------
        tuple of datetime.date
            Its period by default (Gdańskie Wody's provider days end at 05:00 UTC of
            the next day; a Copernicus Marine record the days of its sidecar, ADR-047).
        """
        assert archive.period_start is not None and archive.period_end is not None
        return archive.period_start, archive.period_end

    def published(
        self, descriptor: DatasetDescriptor, /, *, client: httpx.Client
    ) -> tuple[ArchiveFile | None, tuple[Notice, ...]]:
        """
        The file a dataset checked by ``publication`` is published as now.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``publication``.
        client : httpx.Client
            The client of the check, for a request that names the file (PIG-PIB's
            readings: the first and last day of their rows, one query).

        Returns
        -------
        tuple of (ArchiveFile or None, tuple of Notice)
            The file, None when the service publishes nothing now, and the warnings
            of its naming (PIG-PIB's ``window_unexpected``: rows of more or less than
            one calendar month; ``no_readings``: an empty table).

        Raises
        ------
        ObserwatorConnectionError
            If the request naming the file fails (``source_unavailable``).
        ObserwatorDataError
            If the answer naming the file cannot be read.
        ValueError
            For a dataset not checked by ``publication`` (the default: every one).
        """
        raise ValueError(f"{descriptor.key}: {self.provider_id} names no publication")

    def publication_gaps(
        self, descriptor: DatasetDescriptor, raw: Path, /
    ) -> tuple[ArchiveFile, ...]:
        """
        The files of a dataset checked by ``publication`` that no capture can fill now.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``publication``.
        raw : pathlib.Path
            The raw root.

        Returns
        -------
        tuple of ArchiveFile
            None by default; PIG-PIB's readings: every calendar month between the
            first and the last stored that has no version (``not_captured``: the
            service holds the current month only, ADR-035 W5).
        """
        return ()

    def replaced(
        self, archive: ArchiveFile, previous: bytes, data: bytes, /
    ) -> tuple[Notice, ...]:
        """
        The notices of a new version that replaces the current version of its slot.

        Parameters
        ----------
        archive : ArchiveFile
            The file of both versions.
        previous : bytes
            The slot's current version before the new one.
        data : bytes
            The new version.

        Returns
        -------
        tuple of Notice
            None by default; PIG-PIB's ``month_republished`` with the readings
            changed, added and removed (ADR-035 W5).
        """
        return ()

    def period_files(
        self,
        descriptor: DatasetDescriptor,
        raw: Path,
        /,
        *,
        stations: Iterable[str] | None,
        years: frozenset[int] | None = None,
    ) -> tuple[tuple[ArchiveFile, ...], frozenset[str], tuple[PlanAction, ...]]:
        """
        The files of a selection of a dataset checked by ``periods``.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset whose `check_scope` is ``periods``.
        raw : pathlib.Path
            The raw root, whose station lists name the stations and their parameters.
        stations : iterable of str or None
            The selected stations (codes of the provider's grammar); None for every
            station of the stored lists.
        years : frozenset of int or None, optional
            Of a dataset of a station's calendar years (``station_year``: Syke's,
            FMI's), the selected years; None for every year. ``store sync``
            refuse years for any other dataset checked by ``periods``.

        Returns
        -------
        tuple
            The files; the server paths of those kept once, whose stored version
            stays current whatever the source says (a closed station's, SMHI's
            ``active: false``; ``store sync --force`` asks again); and the ``store
            sync`` actions of what cannot be named (a station the stored lists do not
            hold).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) without the station lists in the raw
            root.
        ValueError
            For a dataset not checked by periods (the default: every one).
        """
        raise ValueError(f"{descriptor.key}: {self.provider_id} has no period files")

    def period_status(
        self,
        archive: ArchiveFile,
        meta: Mapping[str, Any],
        /,
        *,
        client: httpx.Client,
        now: datetime,
    ) -> Literal["current", "newer"] | None:
        """
        Whether a stored version of a file checked by ``periods`` is current.

        Parameters
        ----------
        archive : ArchiveFile
            A file of `period_files`.
        meta : Mapping
            The sidecar of the slot's current version.
        client : httpx.Client
            The client of the check, for the request of the period's signal.
        now : datetime.datetime
            The time of the check (UTC).

        Returns
        -------
        {"current", "newer"} or None
            ``current`` when the version is kept without a request or the period's
            signal is the one the version recorded, ``newer`` when it moved; None when
            the source publishes no such period (HTTP 404 or 410).

        Raises
        ------
        httpx.HTTPError
            If the period cannot be asked (a timeout, a network error, another HTTP
            error).
        ObserwatorDataError
            If the period's answer cannot be read.
        ValueError
            For a file not checked by periods (the default: every one).
        """
        raise ValueError(f"{archive.dataset}: {self.provider_id} has no period files")

    def version_extra(
        self, archive: ArchiveFile, raw: Path, /
    ) -> Mapping[str, object] | None:
        """
        What a sync records in the sidecar of a version of a file from the raw root.

        Beside what the download read of the bytes (`DownloadResult.extra`), the
        fields a sync adds to ``extra`` of the version it writes of ``archive``: what
        the raw root says of the file when it is asked (Syke: the check date of its
        site, ``extra.syke.checked``, which `period_files` compares). Bytes already
        stored whose fields differ are written again as a new version, so the current
        version always holds the fields of the last download.

        Parameters
        ----------
        archive : ArchiveFile
            The file a sync downloaded.
        raw : pathlib.Path
            The raw root the version goes to.

        Returns
        -------
        Mapping of str to object or None
            None by default: nothing beside what the download read.
        """
        return None

    # --- station sources ---------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """
        A file of a station-source dataset by its name (ADR-015).

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A station-source dataset of the provider.
        name : str
            A file name in the dataset's ``server_dir``.

        Returns
        -------
        ArchiveFile or None
            A file with a fixed name of the registry by default; None for another name.
        """
        from obserwator.datasets import _fixed_station_file

        return _fixed_station_file(descriptor, name)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """
        Stations of one of the provider's station lists.

        Parameters
        ----------
        content : bytes
            The list as published (or stored).
        kind : {"hydro", "meteo"}
            Its family.
        filename : str
            Its name or address, for errors.

        Returns
        -------
        list of StationListEntry
            One entry per station of the list, in its order.

        Raises
        ------
        ObserwatorDataError
            If the list cannot be read.
        """
        ...

    def live_urls(self, kind: Kind, /) -> list[str]:
        """
        The addresses a live station search of one family reads (its plans).

        Parameters
        ----------
        kind : {"hydro", "meteo"}
            The family.

        Returns
        -------
        list of str
            The addresses in request order; a file named by a listing as a pattern.
        """
        ...

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        Stations of the provider's live station list of one family.

        Parameters
        ----------
        kind : {"hydro", "meteo"}
            The family.
        timeout : float
            Request timeout in seconds.

        Returns
        -------
        list of StationListEntry
            The stations with the coordinates the provider publishes.

        Raises
        ------
        ObserwatorConnectionError
            If the server cannot be reached or answers with an HTTP error.
        ObserwatorDataError
            If an answer cannot be read.
        """
        ...

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """
        Async twin of `live_stations`.

        Parameters
        ----------
        kind : {"hydro", "meteo"}
            The family.
        timeout : float
            Request timeout in seconds.

        Returns
        -------
        list of StationListEntry
            As `live_stations`.
        """
        ...

    # --- the station catalog -----------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """
        The station sources of the provider's catalog in build order, by source name.

        Parameters
        ----------
        raw : pathlib.Path
            The raw root (a source named by its stored versions is looked up there).

        Returns
        -------
        list of (str, ArchiveFile or None)
            Each source's name and file; None for a source of which none is stored.
        """
        ...

    def source_datasets(self) -> list[str]:
        """
        Dataset of each source of `catalog_sources`, in the same order.

        Returns
        -------
        list of str
            Dataset keys, one per source.
        """
        ...

    def optional_action(
        self,
        key: str,
        raw: Path,
        recorded: Mapping[object, object],
        /,
        *,
        catalog: bool,
        cancelled: bool,
    ) -> SourceAction:
        """
        Status and detail of an optional source in a ``stations build`` plan.

        Parameters
        ----------
        key : str
            One of `optional_sources` or `located_by`.
        raw : pathlib.Path
            The raw root.
        recorded : Mapping
            SHA-256 of each source the current catalog was built from, by source name.
        catalog : bool
            Whether the data root holds a catalog of the provider.
        cancelled : bool
            Whether the check was cancelled.

        Returns
        -------
        SourceAction
            The status and the detail of the action.

        Raises
        ------
        ValueError
            For a key that is none of `optional_sources` (the default: every one).
        """
        raise ValueError(f"{key} is no optional source of {self.provider_id}")

    def location_files(self) -> list[tuple[str, bytes | None, Path]]:
        """
        Location files of the provider's catalog outside any dataset, but the user's.

        Returns
        -------
        list of (str, bytes or None, pathlib.Path)
            Source name, content (None when the file is absent) and path of each;
            none by default.
        """
        return []

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        Build the provider's catalog from its stored sources (`build_catalog`).

        Parameters
        ----------
        build : CatalogBuild
            The roots, the user file and the hooks of the build, with its
            publication.

        Returns
        -------
        CatalogReport
            The report of `obserwator.store.build_catalog`.
        """
        ...

    # --- parsers -------------------------------------------------------------------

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
        Normalized records of one stored file of the provider's datasets.

        Parameters
        ----------
        archive : ArchiveFile
            The file (its ``dataset`` selects the parser).
        data : bytes
            The file's content.
        carry, stations, skipped_months
            As `obserwator._parsing.normalize_in_sequence`.
        context : SeriesContext or None, optional
            What the series build gives beside the file (its `series_sources`); None
            outside a build.

        Returns
        -------
        Iterator of NormalizedRecord
            The records in file order.

        Raises
        ------
        ObserwatorValidationError
            If the dataset has no parser (``no_parser_archive``).
        ObserwatorDataError
            If the file cannot be parsed.
        """
        ...

    def no_location(self, properties: Mapping[str, object], /) -> Message | None:
        """
        Why a station of the catalog has no coordinates, in the provider's own words.

        Of a station none of the provider's stored files locates; None (the default) for
        the common sentence (`obserwator.store.cards`).
        """
        return None

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """
        Whether a series reads a file of its ``inputs`` or ``series_sources`` (ADR-034).

        Parameters
        ----------
        series : DatasetDescriptor
            A series dataset with ``inputs``, or with station sources
            (`series_sources`).
        archive : ArchiveFile
            A stored file of one of its inputs or a file of one of its station sources.

        Returns
        -------
        bool
            True by default (every file); Gdańskie Wody's month file only for a series
            holding the variable of its quantity; of Syke's tables of the sites, only
            ``Paikka`` and ``Lippu``.
        """
        return True

    def series_sources(self, series: DatasetDescriptor, /) -> tuple[str, ...]:
        """
        Station sources whose current versions a series of the provider reads (ADR-035).

        A series build reads them beside its inputs and hands them to the parsers
        (`SeriesContext.sources`), and each is an input of every version it builds
        (``source_files``), so a new version of one rebuilds the series.

        Parameters
        ----------
        series : DatasetDescriptor
            A series dataset of the provider.

        Returns
        -------
        tuple of str
            None by default; PIG-PIB's points (``pl.pig.groundwater_stations``) for
            its two series, whose ground elevation gives ``H_asl``.
        """
        return ()

    def series_inputs(
        self, series: DatasetDescriptor, archives: Sequence[ArchiveFile], /
    ) -> tuple[ArchiveFile, ...]:
        """
        The stored files a series build reads, of those the raw root holds.

        Parameters
        ----------
        series : DatasetDescriptor
            A series dataset of the provider.
        archives : sequence of ArchiveFile
            The current version's file of every slot of its inputs it reads
            (`series_reads`).

        Returns
        -------
        tuple of ArchiveFile
            Every one by default; CAMELS-PL's newest release held, so a series comes
            from one release (ADR-036).
        """
        return tuple(archives)

    def before_month(self, archive: ArchiveFile, first: date, /) -> bool:
        """
        Whether a file ends before a month and only completes the month's first hour.

        Such a file is read after the month's own files of its input, and gives the hour
        only where its record is nearer (ADR-060).

        Parameters
        ----------
        archive : ArchiveFile
            A file of an input of a sub-daily series or of profiles.
        first : datetime.date
            The month's first day.

        Returns
        -------
        bool
            False by default; Copernicus Marine's file of the month before.
        """
        return False

    def hourly_points(
        self,
        archive: ArchiveFile,
        data: bytes,
        /,
        *,
        context: SeriesContext | None = None,
    ) -> Iterator[tuple[str, str, list[tuple[object, object]]]]:
        """
        The hours of a stored input file of a sub-daily series (ADR-031, ADR-034).

        Parameters
        ----------
        archive : ArchiveFile
            A file of an input dataset: no capture of IMGW-PIB or ČHMÚ (the store
            reads those itself), or a capture of a provider that reads its own
            (PIG-PIB's ``mwp_auto``, ADR-035).
        data : bytes
            Its content.
        context : SeriesContext or None, optional
            The build's sources, the month built and the scratch kept across its
            files; None outside a build.

        Returns
        -------
        Iterator of (str, str, list)
            Per station and variable, the ``(time, value)`` points (ISO 8601 times
            with a zone).

        Raises
        ------
        ValueError
            For a dataset the adapter reads no hours of (the default: every one; the
            store reads IMGW-PIB's and ČHMÚ's inputs itself).
        """
        raise ValueError(f"{archive.dataset}: {self.provider_id} gives no hours")

    def profile_points(
        self,
        archive: ArchiveFile,
        data: bytes,
        /,
        *,
        context: SeriesContext | None = None,
    ) -> Iterator[
        tuple[str, str, list[tuple[datetime, float, float | None, int | None]]]
    ]:
        """
        The hourly profiles of a stored input file of a profile dataset (ADR-047).

        Parameters
        ----------
        archive : ArchiveFile
            A file of an input dataset of a dataset of the time unit ``profile``.
        data : bytes
            Its content (empty for a file of `large`, read at ``context.file``).
        context : SeriesContext or None, optional
            The build's month (``context.month``); None outside a build.

        Returns
        -------
        Iterator of (str, str, list)
            Per station and variable, the rows ``(hour, depth, value, qc)``: the
            start of the hour (UTC), the depth [m, positive down], the value (None
            for a record whose flag does not count) and the provider's QC flag (None
            without one).

        Raises
        ------
        ValueError
            For a dataset the adapter reads no profiles of (the default: every one).
        """
        raise ValueError(f"{archive.dataset}: {self.provider_id} gives no profiles")

    def series_read(self, context: SeriesContext, label: str, /) -> None:
        """
        Tell what a build's parsers left out or resolved, once its files are read.

        A series build reads the files of one build with one context (ADR-035): every
        input of a series, or the inputs of one month of a sub-daily series; then it
        calls this hook, so the parsers' findings kept in ``context.state`` reach
        ``context.on_notice`` once per build, not once per file.

        Parameters
        ----------
        context : SeriesContext
            The context the build's files were read with.
        label : str
            What was read: a month ``YYYY-MM`` of a sub-daily series, else the
            series' dataset key.

        Returns
        -------
        None
            Nothing by default. PIG-PIB's adapter tells the readings of points its
            points lack (``station_unknown``) and, of a month of its hourly series, the
            hours whose rows differ, the summer-time hours left unresolved, the rows
            after their answers and the rows without their point's id
            (``hour_revised``, ``hour_unresolved``, ``hour_future``,
            ``point_without_id``); of its logger temperature (ADR-041) also the rows
            its rules refuse (``quantity_unknown``, ``value_sentinel``,
            ``date_mismatch``).
        """
        return None

    # --- captures ------------------------------------------------------------------

    def capture(self, answer: Answer, /) -> Path | None:
        """
        Keep an answer of the provider's servers as a capture (ADR-030 D3, ECO-084).

        The hook of the captures: every answer a request path of the provider
        receives goes here (through `obserwator.captures.keep`, which turns a failure
        into one warning record), so no provider can skip it. By default an answer
        of a capture dataset is written to the capture spool
        (``<state_dir>/obserwator/captures/<dataset>/<YYYY-MM-DD>/``, one file per
        answer, ADR-030 D7), which ``store sync`` seals into one version a UTC day;
        an answer of another dataset, or of none, is not kept here (an archive
        download keeps its own version).

        Parameters
        ----------
        answer : Answer
            The answer as it came.

        Returns
        -------
        pathlib.Path or None
            The spool file of the answer; None when its dataset is no capture
            dataset.

        Raises
        ------
        OSError
            If the spool cannot be written.
        """
        from obserwator.captures import write_spool

        return write_spool(answer)

    def capture_extra(
        self, key: str, answers: Iterable[Spooled], /
    ) -> Mapping[str, object]:
        """
        What the provider adds to ``extra.capture`` of a capture version's sidecar.

        Read again from the sidecar alone, without the capture: the ``period`` (the
        first and last UTC day, ISO, whose hours the answers hold) lets a sub-daily
        series read a capture for the months of those days instead of the 43 days
        before its day (ADR-031 D3), and names the years of the version's lines
        (PIG-PIB's W); a harvest by watermark keeps its ``watermark`` (the last
        ``OBJECTID`` of the pages it appended) and the ``count`` of rows it was told.

        Parameters
        ----------
        key : str
            A capture dataset of the provider.
        answers : iterable of Spooled
            The answers of the version, read once in order (a day of the interim capture's backfill
            holds about 500 MB of them: one at a time, never all at once).

        Returns
        -------
        Mapping of str to object
            Empty by default (the days follow from the capture's day, so the
            sidecars of IMGW-PIB and ČHMÚ keep their bytes); PIG-PIB's ``mwp_auto``:
            ``period``, ``watermark`` and ``count`` where its answers give them
            (ADR-035 W9).
        """
        return {}

    def run_file(
        self, descriptor: DatasetDescriptor, data: bytes, /, *, filename: str
    ) -> ArchiveFile | None:
        """
        The file a run of a dataset's answers is kept as, named by what they hold.

        A provider whose datasets are kept as runs of answers (Obserwator's container
        of answers, `obserwator.store.captures.encode`) names the file of one run
        here: what its download names and what ``store import --staging-dir`` writes a
        run of its interim capture as (`staged`).

        Parameters
        ----------
        descriptor : DatasetDescriptor
            A dataset of the provider.
        data : bytes
            The run's answers in Obserwator's container.
        filename : str
            What the answers are called in errors.

        Returns
        -------
        ArchiveFile or None
            None by default and for answers that hold nothing to keep; PIG-PIB's:
            the readings' calendar month (or first and last day) by their rows, the
            points' and the other tables' one file (ADR-035 W4, W5).

        Raises
        ------
        ObserwatorDataError
            If the answers cannot be read.
        """
        return None

    def harvest_answer(self, key: str, address: str, /) -> bool:
        """
        Whether an answer of a capture dataset is one its harvest asks for.

        ``store import --staging-dir`` keeps only those of a run of the interim capture
        (`staged`) in the run day's capture (ADR-035 W15).

        Parameters
        ----------
        key : str
            A capture dataset of the provider.
        address : str
            The address asked (of a POST, its URL with the form as the query).

        Returns
        -------
        bool
            True by default; PIG-PIB's ``mwp_auto``: the automatic points (layer
            0), and of the hourly table the table's count, the rows after a
            watermark and the stored hour 02 of a summer-time start day (W9).
        """
        return True

    def code_meanings(
        self, variable: str, field: Literal["quality", "source_flag"], /
    ) -> Mapping[str, Message]:
        """
        What the provider's own codes beside the values of a variable mean.

        Parameters
        ----------
        variable : str
            A variable of a daily series of the provider.
        field : {"quality", "source_flag"}
            The extra field of a measurement (``DatasetDescriptor.measurement_fields``).

        Returns
        -------
        Mapping of str to Message
            The words of the provider's own dictionary by its codes; none by default. A
            code the dictionary lacks is not here: its meaning is never guessed.
        """
        return {}

    def publication_default(self, key: str, /) -> Literal["public", "private"]:
        """
        Whether a source of the provider is served when the operator says nothing (ADR-030 D5).

        The default follows the source's terms as the provider's intake records them
        (ADR-030 D5); ``[obserwator.capture]`` of ``nogat.toml`` overrides it.

        Parameters
        ----------
        key : str
            A dataset of the provider whose tier is not ``verified``.

        Returns
        -------
        {"public", "private"}
            ``private`` by default: a source whose terms nobody recorded is stored,
            never served.
        """
        return "private"

    def harvest_requests(
        self,
        descriptor: DatasetDescriptor,
        /,
        *,
        start: date,
        end: date,
        stations: Sequence[str] | None,
        session: PacedSession,
        on_notice: NoticeHook | None,
        raw: Path | None = None,
        since: date | None = None,
    ) -> tuple[PacedRequest, ...]:
        """
        The requests of the night's harvest of a capture dataset (ADR-030 D9).

        The adapter reads the station list it needs through ``session`` (paced, its
        answer kept in the spool when it is a capture source's) and returns one
        request per station and source of the closed UTC days ``start`` to ``end``,
        those of one station together; `obserwator.captures.harvest` asks them and the
        spool keeps every answer.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            One of `harvested`.
        start, end : datetime.date
            The first and last UTC day to cover, closed days.
        stations : sequence of str or None
            Station codes to ask (each for every source); None for every station of
            the provider's list.
        session : PacedSession
            The paced requests of the run.
        on_notice : NoticeHook or None
            Receives the warnings of the planning (a station list read only in part).
        raw : pathlib.Path or None, optional
            The raw root the run seals into: of a harvest by watermark (PIG-PIB's
            ``mwp_auto``, ADR-035 W9) where the last ``OBJECTID`` captured comes from;
            None outside a ``store sync``.
        since : datetime.date or None, optional
            Of a harvest by watermark, a back-fill instead: the rows before the oldest
            one held, newest first, down to this stored day (ADR-082).

        Returns
        -------
        tuple of PacedRequest
            The requests in order.

        Raises
        ------
        ObserwatorConnectionError
            If the station list cannot be read (``source_unavailable``).
        ObserwatorDataError
            If the station list cannot be parsed.
        ObserwatorCancelledError
            If the session's ``cancel`` returned True.
        ValueError
            For a dataset it does not harvest (the default: every one).
        """
        raise ValueError(f"{descriptor.key}: {self.provider_id} harvests no answers")

    def harvest_rows(
        self,
        descriptor: DatasetDescriptor,
        /,
        *,
        client: httpx.Client,
        raw: Path,
        since: date | None = None,
    ) -> int | None:
        """
        How many rows a harvest by watermark would ask for now, by one or two requests.

        For the plan of ``store sync --check``; ``raw`` and ``since`` as
        `harvest_requests` takes them. None for a harvest of another kind (the default).
        """
        return None

    def harvest_review(
        self,
        descriptor: DatasetDescriptor,
        outcomes: Sequence[PacedOutcome],
        /,
        *,
        on_notice: NoticeHook,
    ) -> Mapping[str, object]:
        """
        Tell what the answers of a harvest show beyond its failures (ADR-030 D9).

        `obserwator.captures.harvest` calls it once the run is over, before its
        ``harvest_done`` notice; the envelope's status and the report do not change.
        What it returns joins the harvest's record in the sidecar of the version that
        holds the run's answers (``extra.capture.harvest``, ADR-056 D2), so the raw
        root keeps it with the answers.

        Parameters
        ----------
        descriptor : DatasetDescriptor
            One of `harvested`.
        outcomes : sequence of PacedOutcome
            What came of each request of the run, in order (`PacedSession.run`).
        on_notice : NoticeHook
            Receives the notices.

        Returns
        -------
        Mapping of str to object
            Empty by default. ČHMÚ's adapter tells of ``cz.chmu.hydro_recent``, per
            station and UTC day, the day files ČHMÚ has not published
            (``day_files_missing``, a 404), those ending before 23:00 UTC of their day
            (``day_files_short``) and those its listing asked again
            (``day_files_asked_again``, info; ADR-030 erratum of 2026-12-09), and
            returns the same as
            ``gaps``: ``missing`` and ``asked_again`` (each ``station`` and ``day``)
            and ``short`` (each also its ``last`` time, UTC, or None).
        """
        return {}

    def live_tail(
        self, code: str, /, *, hours: int, timeout: float
    ) -> tuple[Answer, ...]:
        """
        The operational answers of one station asked live (the GUI's live tail, ADR-030's step O6).

        Every answer belongs to `live_source` and goes to the capture spool as the
        library's requests keep them (ADR-030 D3); the answers are returned whatever their
        status. `obserwator.store.subdaily.tail_hours` reads their full hours.

        Parameters
        ----------
        code : str
            A station code of the provider.
        hours : int
            How many hours back the answers should reach, where the source takes it.
        timeout : float
            Timeout of each request in seconds.

        Returns
        -------
        tuple of Answer
            One per request, in order; none by default (no live tail).

        Raises
        ------
        ObserwatorConnectionError
            If a request gets no answer (``source_unavailable``).
        """
        return ()

    def current_urls(self, kind: Kind, /, *, station: str | None) -> list[str]:
        """
        The addresses a read of current values asks first (the plan of ``current read``).

        Parameters
        ----------
        kind : {"hydro", "meteo", "groundwater"}
            A kind of `current_sources`.
        station : str or None
            The one station read, or None for every station.

        Returns
        -------
        list of str
            The addresses known before any answer (a read that lists its stations
            first names that list); none by default.
        """
        return []

    def current_values(
        self,
        kind: Kind,
        /,
        *,
        station: str | None,
        variables: frozenset[str],
        timeout: float,
        on_notice: NoticeHook | None = None,
    ) -> list[CurrentValue]:
        """
        The current values of the provider's stations of one kind (``current read``).

        Each answer of a capture dataset goes to the capture spool as the library's
        requests keep them (ADR-030 D3, D7). A station the answers do not hold (an
        answer 404 for it) gives no value, and so does a variable without a value.

        Parameters
        ----------
        kind : {"hydro", "meteo", "groundwater"}
            A kind of `current_sources`.
        station : str or None
            The one station read (a code of the provider's grammar), or None for
            every station; never None for a kind of `current_by_station`.
        variables : frozenset of str
            The ids of the registry's variables wanted; the adapter may skip the
            requests of the others.
        timeout : float
            Timeout of each request in seconds.
        on_notice : NoticeHook or None, optional
            Receives the warning ``stations_failed`` of a read of every station that
            leaves out those whose own request failed (`obserwator.current`).

        Returns
        -------
        list of CurrentValue
            The newest value of each station and variable, the stations in the order
            of the provider's answers; none by default.

        Raises
        ------
        ObserwatorConnectionError
            If a request gets no answer or an HTTP error (``source_unavailable``).
        ObserwatorDataError
            If an answer cannot be read.
        ObserwatorError
            ``forbidden`` without the provider's key (``missing_credentials``).
        """
        return []
