"""
The operator's instance on the REST routes (ADR-025).

With ``[obserwator.instance]`` in ``nogat.toml`` the REST server serves only what the
instance serves; without the section nothing changes. `check_start` refuses the start
on a provider file of ``nogat.toml`` that cannot be used (ADR-033), reads the section as
the server starts (`served_instance` keeps it for the process) and stops the start on a
problem of it, on a run key held by a variable (`check_run_key`), on a root of a layout
this version does not read (`check_root_layout`) and, with the section, on a weak run key
(`check_credentials`; only a warning without it). `scope_of` gives each request of a
catalog command its `Scope`, or None without an instance:

- before the root: a route of IMGW-PIB's current data while IMGW-PIB is ``off`` and a
  route of PMAXTP with ``pmaxtp = "off"`` are ``not_found`` before any request;
  `Scope.version` refuses a ``version`` of a provider that is ``off`` by its path alone,
  so a version that exists answers like one that does not, and so a version of a
  dataset under the E-OBS data policy while ``e_obs`` is off (``restricted``);
- after `validate_command` (`Scope.guard`, also for ``?check=true``): a provider, a
  dataset or a station an option names and the instance does not serve is ``not_found``
  (``details.reason`` ``not_served``; a station by `Instance.serves_station`, which
  answers a code that does not exist the same way), and so is the provider file of
  ``store import`` that adds such a provider; a PMAXTP point outside a clipped
  area is ``not_found`` (``outside_area``); a command whose answer would hold stations
  outside a clipped area and cannot be reduced exactly is ``forbidden``
  (``instance_clip``); ``stations find`` and ``stations export`` without a provider name
  the one provider served; ``catchments build`` of a provider that is ``off`` is
  ``forbidden`` (``not_served``, ADR-037), and catchments of a collection that is a
  provider of its own and ``off`` (CAMELS-CZ, ADR-076) are ``not_found``; a
  dataset under the E-OBS data policy (`ProviderAdapter.restricted`: CAMELS-PL's release,
  E-OBS series and simulations, ADR-036) that an option or a plan item names is
  ``not_found`` (``restricted``) while ``e_obs`` is off (`Instance.serves_dataset`), also
  without the section: the default instance has it off;
- the run (`Scope.run`): a list keeps the items served before it is paged with the
  catalog's own cursors, and its lines are derived from the page as `run_command`
  derives them (``datasets list`` and ``store list`` leave out the restricted datasets
  while ``e_obs`` is off); ``store info`` names the providers served, ``stations
  export``, ``catchments list`` and ``catchments export`` keep the stations
  `Instance.keeps`, ``current read`` the rows of the stations served (with ``clip``
  those of the data root's catalogs inside the area, its lines kept) and ``pmaxtp
  read`` refuses a cell outside a clipped area.

The CLI and the MCP server never apply an instance.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, NoReturn, cast

from obserwator.api.front import front_keys
from obserwator.api.publication import private_keys
from obserwator.attribution import Attribution
from obserwator.commands import _ATTRIBUTIONS, _GROUP_PROVIDERS, run_command
from obserwator.config import (
    REGISTERED_PORT,
    check_credentials,
    check_root_layout,
    check_run_key,
    deprecated_credentials,
    deprecated_settings,
    settings,
)
from obserwator.current import CurrentReading
from obserwator.datasets import (
    DatasetDescriptor,
    _archive_from_path,
    check_provider_files,
    datasets,
    get_dataset,
    get_provider,
    provider_files,
    providers,
    resolve_dataset_key,
)
from obserwator.exceptions import ObserwatorError, ObserwatorValidationError
from obserwator.instance import Instance, load_instance, provider_of_code
from obserwator.messages import message
from obserwator.models import PMaXTPResult
from obserwator.store import (
    AnalysisResult,
    AnalysisSummary,
    analysis_definitions,
    current_version,
    list_analyses,
)
from obserwator.store.export import _catalogs
from obserwator.store.reader import CATCHMENTS, CatchmentsSlot, catchments_slot
from obserwator.store.served import private_inputs, refuse_private
from obserwator.store.snapshot import series_slots
from obserwator.store.types import (
    CommandResult,
    DataCommand,
    Page,
    RootKind,
    StoreInfo,
    StorePlan,
    cursor_index,
    page_cursor,
)

__all__ = ["Scope", "check_start", "scope_of", "served_instance"]

_LOG = logging.getLogger(__name__)


@functools.cache
def served_instance() -> Instance | None:
    """
    The instance this process serves: ``[obserwator.instance]``, read once (ADR-025 D1).

    Returns
    -------
    Instance or None
        The section, None without it.

    Raises
    ------
    ObserwatorValidationError
        A problem of the section (`load_instance`); an error is not kept, so the
        next call reads the file again.
    """
    return load_instance()


def check_start(*, warn: bool = True) -> Instance | None:
    """
    Check what the REST server serves as it starts (ADR-025 D1, D10, D11, ADR-033).

    Parameters
    ----------
    warn : bool, optional
        Log a weak run key of a server without an instance, and what 4.0.0 changes for
        this server: a variable that gives a key, the public mode, the default port
        when none is set; ``obserwator server`` checks before it starts the server,
        whose start logs them.

    Returns
    -------
    Instance or None
        The instance the server applies (`served_instance`).

    Raises
    ------
    ObserwatorValidationError
        A run key held by ``OBSERWATOR_API_KEY`` itself (``details.reason``
        ``credential_in_environment``, `check_run_key`), a provider file of
        ``nogat.toml`` that cannot be used (its ``details.option``
        ``provider_file.<field>`` and ``details.path``; `check_provider_files`), a
        problem of ``[obserwator.instance]`` (``details.option``
        ``instance.<field>``) or, with the section, a weak run key
        (``details.option`` the variable, ``details.reason`` the problem).
    ObserwatorError
        The file of the clients' keys cannot be used (`obserwator.api.front`).
    ObserwatorStoreError
        ``store_unavailable``: ``OBSERWATOR_ROOT`` or ``OBSERWATOR_RAW_ROOT`` holds
        a root of a layout this version does not read.
    """
    check_run_key()
    front_keys()
    check_provider_files()
    instance = served_instance()
    roots: tuple[tuple[RootKind, Path | None], ...] = (
        ("data", settings.root),
        ("raw", settings.raw_root),
    )
    for kind, root in roots:
        # A relative root is refused by every request (503), as without an instance.
        if root is not None and root.is_absolute():
            check_root_layout(root, kind)
    if instance is not None or warn:
        check_credentials("token", strict=instance is not None and instance.declared)
    if warn:
        for problem in (*deprecated_credentials(), *deprecated_settings(settings)):
            _LOG.warning("%s", problem["message"])
        if "port" not in settings.model_fields_set:
            port = message(
                "config.deprecated_default_port",
                port=settings.port,
                registered=REGISTERED_PORT,
            )
            _LOG.warning("%s", port)
    return instance


def scope_of(spec: DataCommand) -> Scope | None:
    """
    The instance's part in a request of ``spec``; None without an instance.

    Parameters
    ----------
    spec : DataCommand
        The catalog command of the request.

    Returns
    -------
    Scope or None
        What the instance does before, during and after the command.

    Raises
    ------
    ObserwatorError
        ``not_found`` before any request: a route of IMGW-PIB's current data while
        IMGW-PIB is ``off`` (``details.reason`` ``not_served``), a route of PMAXTP with
        ``pmaxtp = "off"`` (``pmaxtp_off``).
    """
    instance = served_instance()
    if instance is None:
        return None
    group = spec.name.split(" ", 1)[0]
    if group == "pmaxtp" and not instance.pmaxtp:
        raise _not_found(message("instance.pmaxtp_off"), "pmaxtp_off")
    # IMGW-PIB's own current views; ``current read`` is guarded by its provider option.
    if (
        group == "current"
        and spec.function != "read_current"
        and not instance.serves(_GROUP_PROVIDERS[group])
    ):
        raise _not_found(_not_served(_GROUP_PROVIDERS[group]), "not_served")
    return Scope(instance, spec)


class Scope:
    """
    What the instance does to one request of a catalog command (see the module).

    Parameters
    ----------
    instance : Instance
        The instance the server applies.
    spec : DataCommand
        The command of the request.
    """

    def __init__(self, instance: Instance, spec: DataCommand) -> None:
        self.instance = instance
        self.spec = spec
        self._codes: frozenset[str] | None = None

    @functools.cached_property
    def private(self) -> frozenset[str]:
        """The datasets of private sources (ADR-030 D5), read once per request."""
        return private_keys()

    def version(self, parts: Sequence[str]) -> None:
        """
        Refuse a ``version`` the instance does not serve, by its path alone.

        A version of a provider that is ``off``, or of a dataset under the E-OBS data
        policy while ``e_obs`` is off (`Instance.serves_dataset`, ADR-036).

        Parameters
        ----------
        parts : sequence of str
            The segments of the version's path below the root, checked for their
            form (``<tree>/versions/…``) but not for existence: a version that
            exists answers like one that does not.

        Raises
        ------
        ObserwatorError
            ``not_found`` (``details.option`` ``version_path``, ``reason``
            ``not_served`` or ``restricted``).
        """
        owner = _version_provider(parts)
        if owner is not None and not self.instance.serves(owner):
            raise _not_found(
                _not_served(owner), "not_served", "version_path", "/".join(parts)
            )
        restricted = _version_restricted(self.instance, parts)
        if restricted is not None:
            raise _not_found(
                message("api.dataset_restricted", dataset=restricted),
                "restricted",
                "version_path",
                "/".join(parts),
            )

    def guard(self, options: dict[str, object]) -> None:
        """
        Refuse what the options name and the instance does not serve.

        Called with the options `validate_command` normalized (keys of datasets,
        identifiers of providers), before the command runs or plans, so nothing is
        requested of what is refused. ``stations find`` and ``stations export``
        without ``provider`` get the one provider served.

        Parameters
        ----------
        options : dict of str to object
            The normalized options; changed in place by the narrowing.

        Raises
        ------
        ObserwatorError
            ``not_found`` for a provider, dataset, station or PMAXTP point not
            served (``details.option`` the option, ``details.reason`` ``not_served``,
            ``restricted`` or ``outside_area``); ``forbidden`` (``instance_clip``)
            for a command whose answer a clipped area cannot reduce exactly, or
            (``not_served``) for ``analyses build`` while the data root holds data of
            a provider that is ``off``.
        ObserwatorValidationError
            Option ``provider``: several providers are served and none is named.
        """
        default = next(
            (o.default for o in self.spec.options if o.name == "provider"), None
        )
        provider = options.get("provider", default)
        if isinstance(provider, str) and not self.instance.serves(provider):
            raise _not_found(_not_served(provider), "not_served", "provider", provider)
        for name in ("dataset", "datasets"):
            for key in _names(options.get(name)):
                self._dataset(get_dataset(key), name)
        if self.spec.name != "current synop":  # a SYNOP index is no station code
            for name in ("station", "stations"):
                for code in _names(options.get(name)):
                    self._station(code, name)
        plan = options.get("plan")
        if isinstance(plan, Path):
            self._plan(StorePlan.from_json(plan))
        rule = _RULES.get(self.spec.name)
        if rule is not None:
            rule(self, options)

    def run(
        self,
        options: Mapping[str, object],
        *,
        run: Callable[..., CommandResult[object]] = run_command,
    ) -> CommandResult[object]:
        """
        Run the command and keep of its answer what the instance serves.

        Parameters
        ----------
        options : Mapping of str to object
            The guarded options (`guard`); a list's ``limit`` and ``cursor`` page the
            items served.
        run : callable, optional
            Runs the command as `run_command` does (its signature): `run_command`, or a
            server's answer from its own cache (`obserwator.api.public`).

        Returns
        -------
        CommandResult
            The envelope of `run_command` (``stations export`` with `Instance.keeps`),
            reduced: a list to the items served and their page, with the lines of
            that page; ``store info`` to the providers served; the lines of
            ``stations export`` to those of the catalogs exported.

        Raises
        ------
        ObserwatorError
            As `run_command`; ``not_found`` (``outside_area``) for a PMAXTP cell read
            outside a clipped area.
        """
        name = self.spec.name
        given = dict(options)
        if name == "series read":
            # Nothing to filter in one station's records, too many to hold beside a page.
            return run(name, options=given, keep=self.instance.keeps)
        limit = cast("int | None", given.pop("limit", None))
        cursor = cast("str | None", given.pop("cursor", None))
        envelope = run(name, options=given, keep=self.instance.keeps)
        if envelope.result is None:
            return envelope
        if self.spec.result == "list":
            return self._page(envelope, given, limit, cursor)
        answer = _ANSWERS.get(name)
        return envelope if answer is None else answer(self, envelope, given)

    def keeps_station(
        self,
        code: str,
        longitude: float | None = None,
        latitude: float | None = None,
        provider: str | None = None,
    ) -> bool:
        """
        Whether a station of an answer is served: its provider, then its place.

        With ``clip`` an item with a location is kept inside the area
        (`Instance.keeps_point`); one without by its code (`serves_station`).
        """
        if provider is not None and not self.instance.serves(provider):
            return False
        if not self.instance.clips:
            return True
        if longitude is not None and latitude is not None:
            return self.instance.keeps_point(longitude, latitude)
        return self.serves_station(code)

    def serves_station(self, code: str) -> bool:
        """
        Whether a station named by its code is served (`Instance.serves_station`).

        With ``clip`` the station is one of `Instance.catalog_codes` of the server's
        data root (none without that root), read once per request: a list asks for
        every item.
        """
        if not self.instance.clips:
            return self.instance.serves_station(code, None)
        if self._codes is None:
            root = _data_root()
            self._codes = (
                frozenset() if root is None else self.instance.catalog_codes(root)
            )
        return code in self._codes

    def serves_dataset(self, descriptor: DatasetDescriptor) -> bool:
        """
        Whether a dataset is served: its provider is, PMAXTP's needs ``pmaxtp``.

        One under the E-OBS data policy needs ``e_obs`` (`Instance.serves_dataset`).
        """
        return self.instance.serves_dataset(descriptor.key) and (
            descriptor.time_unit != "cell" or self.instance.pmaxtp
        )

    def clipped(self) -> NoReturn:
        """Refuse the command: its answer would hold stations outside the area."""
        raise ObserwatorError(
            message("instance.clip_refused", command=self.spec.name),
            code="forbidden",
            details={"reason": "instance_clip"},
        )

    def _dataset(self, descriptor: DatasetDescriptor, option: str) -> None:
        if not self.instance.serves(descriptor.provider):
            raise _not_found(
                _not_served(descriptor.provider), "not_served", option, descriptor.key
            )
        if not self.instance.serves_dataset(descriptor.key):
            raise _not_found(
                message("api.dataset_restricted", dataset=descriptor.key),
                "restricted",
                option,
                descriptor.key,
            )
        if not self.serves_dataset(descriptor):
            raise _not_found(
                message("instance.pmaxtp_off"), "pmaxtp_off", option, descriptor.key
            )

    def _station(self, code: str, option: str) -> None:
        if not self.serves_station(code):
            raise _not_found(
                message("instance.station_not_served", station=code),
                "not_served",
                option,
                code,
            )

    def _plan(self, plan: StorePlan) -> None:
        """A plan of ``store sync``: the dataset and, with ``clip``, the station of each item."""
        for item in plan.items:
            descriptor = get_dataset(item.archive.dataset)
            self._dataset(descriptor, "plan")
            if self.instance.clips and descriptor.archive_scope != "country":
                code = item.station_code or item.archive.station_code
                if code is None:  # a SYNOP archive is named by no station code
                    self.clipped()
                self._station(code, "plan")

    def _page(
        self,
        envelope: CommandResult[object],
        options: Mapping[str, object],
        limit: int | None,
        cursor: str | None,
    ) -> CommandResult[object]:
        """The items served, paged and attributed as `run_command` pages a list."""
        kept = _ITEMS.get(self.spec.name)
        found = tuple(cast("Iterable[object]", envelope.result))
        items = found if kept is None else tuple(i for i in found if kept(self, i))
        start = 0 if cursor is None else cursor_index(cursor)
        end = len(items) if limit is None else min(start + limit, len(items))
        truncated = end < len(items)
        chosen = items[start:end]
        if self.spec.name == "store list":
            chosen = tuple(_without_private(self, item) for item in chosen)
        lines = Attribution()
        if self.spec.name in _ATTRIBUTIONS:
            lines = _ATTRIBUTIONS[self.spec.name](dict(options), chosen)
        return replace(
            envelope,
            result=chosen,
            page=Page(len(items), page_cursor(end) if truncated else None, truncated),
            attribution=lines.attribution,
            terms_notice=lines.terms_notice,
        )


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _not_found(
    detail: str, reason: str, option: str | None = None, value: object = None
) -> ObserwatorError:
    """``not_found`` of something the instance does not serve."""
    details: dict[str, object] = {}
    if option is not None:
        details["option"] = option
    if value is not None:
        details["value"] = value
    details["reason"] = reason
    return ObserwatorError(detail, code="not_found", details=details)


def _not_served(provider: str) -> str:
    return message("instance.not_served", provider=get_provider(provider).short_name)


def _outside(latitude: float, longitude: float, option: str) -> ObserwatorError:
    return _not_found(
        message("instance.outside_area", latitude=latitude, longitude=longitude),
        "outside_area",
        option,
    )


def _names(value: object) -> tuple[str, ...]:
    """The texts of a normalized option: none, one, or a tuple of them."""
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in cast("Iterable[object]", value))


def _data_root() -> Path | None:
    """The server's data root, whose catalogs locate the stations of a clipped area."""
    root = settings.root
    return root if root is not None and root.is_absolute() else None


def _archive_datasets(rest: Sequence[str]) -> list[DatasetDescriptor]:
    """
    The datasets whose server directory a path below ``archives/versions`` lies in.

    The releases of the CAMELS family share one directory (ADR-073): of them only those
    whose ZIP has the name of the slot, ``…/files/<name>/``, where any has.
    """
    path = "/".join(rest)
    found = [
        item
        for item in datasets()
        if item.server_dir is not None and path.startswith(f"{item.server_dir}/")
    ]
    if len(found) < 2 or any(item.time_unit != "release" for item in found):
        return found
    slot = f"{'/'.join(rest[:5])}.zip"
    return [item for item in found if _archive_from_path(item.key, slot)] or found


def _version_provider(parts: Sequence[str]) -> str | None:
    """
    The provider a version's path names; None when the path names none.

    ``series/versions/<slug>/`` names its dataset, ``analyses/versions/<key prefix>/``
    its provider, ``archives/versions/<server path>`` the dataset whose server
    directory it lies in, ``catchments/versions/<directory>/`` the provider its slot
    follows (`CatchmentsSlot.follows`, ADR-037, ADR-076); PMAXTP has its own switch
    (`scope_of`).
    """
    tree, rest = parts[0], parts[2:]
    if tree == "catchments":
        directory = "/".join(parts[:3])
        return next(
            (i.follows for i in CATCHMENTS.values() if i.directory == directory), None
        )
    try:
        if tree == "series":
            return get_dataset(rest[0]).provider
        if tree == "analyses":
            return get_provider(rest[0]).id
    except ObserwatorValidationError:
        return None
    if tree == "archives":
        owners = {item.provider for item in _archive_datasets(rest)}
        return owners.pop() if len(owners) == 1 else None
    return None


def _version_restricted(instance: Instance, parts: Sequence[str]) -> str | None:
    """
    The dataset a version's path names that only ``e_obs`` would serve (ADR-036).

    ``series/versions/<slug>/`` names its dataset, ``archives/versions/<server path>``
    the datasets whose server directory it lies in (every one of them must be refused
    for that alone); None when the path names a dataset served, one of a provider
    that is ``off`` (`Scope.version` refuses it as ``not_served``) or none.
    """
    tree, rest = parts[0], parts[2:]
    keys: list[str] = []
    if tree == "series":
        try:
            keys = [get_dataset(rest[0]).key]
        except ObserwatorValidationError:
            return None
    elif tree == "archives":
        keys = [item.key for item in _archive_datasets(rest)]
    refused = [
        key
        for key in keys
        if instance.serves(get_dataset(key).provider)
        and not instance.serves_dataset(key)
    ]
    return refused[0] if refused and len(refused) == len(keys) else None


def _slot_dataset(slot: str | None) -> str | None:
    """The dataset key of an archive, series or profiles slot (`StoreEntry.slot`); None else."""
    kind, _, rest = (slot or "").partition(":")
    return rest.split(":", 1)[0] if kind in ("archive", "series", "profiles") else None


# --------------------------------------------------------------------------
# Rules of single commands
# --------------------------------------------------------------------------


def _narrow(scope: Scope, options: dict[str, object]) -> None:
    """
    Without ``provider`` and with a provider ``off``: the one provider served.

    Only the providers a search without a provider asks count: one off by default
    (ADR-034) is asked only where named, so it narrows nothing.
    """
    instance = scope.instance
    if "provider" in options or instance.complete:
        return
    served = instance.served
    if len(served) == 1:
        options["provider"] = served[0]
        return
    if not served:
        raise _not_found(message("api.no_provider_served"), "not_served", "provider")
    off = [
        get_provider(p).short_name for p in instance.providers if not instance.serves(p)
    ]
    raise ObserwatorValidationError(
        message("instance.provider_needed", option="provider", off=", ".join(off)),
        details={"option": "provider", "allowed": list(served)},
    )


def _unclipped(scope: Scope, options: dict[str, object]) -> None:
    """A command whose answer a clipped area cannot reduce exactly."""
    if scope.instance.clips:
        scope.clipped()


def _selection(scope: Scope, options: dict[str, object]) -> None:
    """Per-station files with ``clip``: only of the stations named (served)."""
    if not scope.instance.clips or "stations" in options or "plan" in options:
        return
    if any(
        get_dataset(key).archive_scope != "country"
        for key in _names(options.get("datasets"))
    ):
        scope.clipped()


def _point(scope: Scope, options: dict[str, object]) -> None:
    """A PMAXTP point outside a clipped area, before any request."""
    latitude = cast(float, options["latitude"])
    longitude = cast(float, options["longitude"])
    if not scope.instance.keeps_point(longitude, latitude):
        raise _outside(latitude, longitude, "latitude")


def _analyses_build(scope: Scope, options: dict[str, object]) -> None:
    """
    ``analyses build`` while the data root holds data of a provider that is ``off``.

    A build (and its plan) names every provider with series to analyse or an
    analyses version, which no option narrows: it is refused then.
    """
    root = cast(Path, options["root"])
    keys = sorted({key for d in analysis_definitions() for key in d.datasets()})
    for owner in providers():
        if scope.instance.serves(owner.id):
            continue
        own = [key for key in keys if get_dataset(key).provider == owner.id]
        slots = [slot for key in own for slot in series_slots(key, root)]
        slots.append(f"analyses:{owner.key_prefix}.analyses")
        if any(current_version(root, slot=slot) is not None for slot in slots):
            raise ObserwatorError(
                message(
                    "api.command_touches_off_provider",
                    command=scope.spec.name,
                    provider=owner.short_name,
                ),
                code="forbidden",
                details={"reason": "not_served"},
            )


def _read_private(scope: Scope, summary: AnalysisSummary) -> bool:
    """Whether a stored result read a private dataset (ADR-030 D5)."""
    return any(source.dataset in scope.private for source in summary.inputs)


def _analyses_export(scope: Scope, options: dict[str, object]) -> None:
    """``analyses export`` of a result that read a private dataset: ``not_found``."""
    station = str(options["station"])
    private = private_inputs(station)
    if not private:
        return
    stored = list_analyses(
        cast("Path | None", options.get("version_path")),
        root=cast("Path | None", options.get("root")),
        station=station,
    )
    named = _names(options.get("analyses"))
    for item in stored:
        if not named or item.analysis in named:
            read = (source.dataset for source in item.inputs)
            refuse_private(item.analysis, read, private)


def _catchments(scope: Scope, options: dict[str, object]) -> None:
    """
    Catchments whose collection is a provider of its own that is ``off`` (ADR-076).

    ČHMÚ's gauges are served by default, CAMELS-CZ's boundaries of their catchments are
    not: their licence is stricter. The provider is the one named, else that of the
    stations, else IMGW-PIB (`choose_index`); a version is refused by its path
    (`Scope.version`).
    """
    codes = [*_names(options.get("station")), *_names(options.get("stations"))]
    named = options.get("provider") or (provider_of_code(codes[0]) if codes else None)
    found = CATCHMENTS.get(str(named))
    if found is not None and not _serves_collection(scope.instance, found):
        raise _not_found(
            _not_served(found.follows), "not_served", "provider", found.provider
        )


def _serves_collection(instance: Instance, item: CatchmentsSlot) -> bool:
    """Whether the collection of the catchments, a provider of its own, is served."""
    return item.follows == item.provider or instance.serves(item.follows)


def _catchments_build(scope: Scope, options: dict[str, object]) -> None:
    """
    ``catchments build`` of a provider that is ``off``: it writes catchments of its gauges.

    The catchments follow the provider's filter (ADR-037), so a build (and its plan) is
    refused as ``analyses build`` is with data of a provider that is ``off``.
    """
    _catchments(scope, options)
    provider = str(options.get("provider", "IMGW"))
    if not scope.instance.serves(provider):
        raise ObserwatorError(
            message(
                "api.command_touches_off_provider",
                command=scope.spec.name,
                provider=get_provider(provider).short_name,
            ),
            code="forbidden",
            details={"reason": "not_served"},
        )


def _provider_file(scope: Scope, options: dict[str, object]) -> None:
    """
    ``store import`` of a provider that is ``off``, by the provider its file adds.

    A path that names no provider file is left to the import, which refuses it.
    """
    path = options.get("provider_file")
    found = provider_files().find(path) if isinstance(path, Path) else None
    if found is not None and not scope.instance.serves(found.id):
        raise _not_found(
            _not_served(found.id), "not_served", "provider_file", str(path)
        )


_RULES: dict[str, Callable[[Scope, dict[str, object]], None]] = {
    "stations find": _narrow,
    "stations export": _narrow,
    "current synop": _unclipped,
    "store export": _unclipped,
    "store check": _selection,
    "store sync": _selection,
    "store import": _provider_file,
    "pmaxtp fetch": _point,
    "pmaxtp url": _point,
    "pmaxtp check": _point,
    "pmaxtp sync": _point,
    "analyses build": _analyses_build,
    "analyses export": _analyses_export,
    "catchments build": _catchments_build,
    "catchments list": _catchments,
    "catchments read": _catchments,
    "catchments export": _catchments,
}
"""What a command refuses or narrows beyond the options every command guards."""


def _located(scope: Scope, item: Any) -> bool:
    """A live reading or water state: by the location it carries, else by its code."""
    return scope.keeps_station(item.station_code, item.longitude, item.latitude)


def _found(scope: Scope, item: Any) -> bool:
    """
    A station of ``stations find``: by its provider and its code.

    As every route naming a station (`Scope.serves_station`): with ``clip`` the data
    root's catalogs decide, not the coordinates of a live list.
    """
    return scope.keeps_station(item.station_code, provider=item.provider)


def _scanned(scope: Scope, item: Any) -> bool:
    """
    A version or problem of ``store list`` or ``store versions``: by provider and dataset.

    A problem that names no slot (an unknown directory, a stale staging directory)
    names no provider either: kept only while every provider served by default is
    served (`Instance.complete`). One of a dataset under the E-OBS data policy is
    kept only with ``e_obs`` (`Instance.serves_dataset`, ADR-036), and one of a private
    source never, as every other route leaves it out (`obserwator.api.publication`).
    Catchments of a collection that is a provider of its own are kept while that one is
    served too (ADR-076).
    """
    instance = scope.instance
    if item.provider is None:
        return instance.complete
    catchments = catchments_slot(item.slot)
    if catchments is not None and not _serves_collection(instance, catchments):
        return False
    key = _slot_dataset(item.slot)
    if key in scope.private:
        return False
    restricted = {k for owner in providers() for k in owner.adapter.restricted}
    if key is not None and key in restricted and not instance.serves_dataset(key):
        return False
    return instance.serves(item.provider)


def _without_private(scope: Scope, item: Any) -> Any:
    """
    An entry of ``store list`` whose sidecar names no private dataset it was made from.

    The sidecar of a station catalog lists the series whose stations it holds, that of
    the analyses the series they read (``extra``).
    """
    if item.meta is None or not scope.private:
        return item

    def named(value: object) -> bool:
        key = value.get("dataset") if isinstance(value, Mapping) else None
        return isinstance(key, str) and resolve_dataset_key(key) in scope.private

    extra = {
        name: [part for part in value if not named(part)]
        if isinstance(value, list | tuple)
        else value
        for name, value in item.meta.extra.items()
    }
    return replace(item, meta=replace(item.meta, extra=extra))


_ITEMS: dict[str, Callable[[Scope, Any], bool]] = {
    "datasets list": lambda scope, item: scope.serves_dataset(item),
    "datasets providers": lambda scope, item: scope.instance.serves(item.id),
    "stations find": _found,
    "current hydro": _located,
    "current meteo": _located,
    "current hydro-states": _located,
    "store list": _scanned,
    "store versions": _scanned,
    "series summary": lambda scope, item: scope.keeps_station(item.station_code),
    "analyses list": lambda scope, item: not _read_private(scope, item),
}
"""The items a list keeps; the other lists are already narrowed by their options."""


def _store_info(
    scope: Scope, envelope: CommandResult[object], options: Mapping[str, object]
) -> CommandResult[object]:
    info = cast(StoreInfo, envelope.result)
    served = tuple(p for p in info.providers if scope.instance.serves(p.id))
    return replace(envelope, result=replace(info, providers=served))


def _pmaxtp_read(
    scope: Scope, envelope: CommandResult[object], options: Mapping[str, object]
) -> CommandResult[object]:
    cell = cast(PMaXTPResult, envelope.result)
    if not scope.instance.keeps_point(cell.longitude, cell.latitude):
        raise _outside(cell.latitude, cell.longitude, "ind_x")
    return envelope


def _stations_export(
    scope: Scope, envelope: CommandResult[object], options: Mapping[str, object]
) -> CommandResult[object]:
    """The lines of the catalogs exported: those holding a station the instance keeps."""
    lines = Attribution()
    for catalog in _catalogs(
        cast(Path, options["root"]),
        cast("str | None", options.get("provider")),
        cast("str | None", options.get("kind")),
        scope.instance.keeps,
    ):
        lines |= catalog.lines
    return replace(
        envelope, attribution=lines.attribution, terms_notice=lines.terms_notice
    )


def _current_rows(
    scope: Scope, envelope: CommandResult[object], options: Mapping[str, object]
) -> CommandResult[object]:
    """``current read``: the rows of the stations served, the reading's lines kept."""
    reading = cast(CurrentReading, envelope.result)
    rows = tuple(
        row
        for row in reading.rows
        if scope.keeps_station(row.station, provider=row.provider)
    )
    return replace(envelope, result=replace(reading, rows=rows))


def _analysis_read(
    scope: Scope, envelope: CommandResult[object], options: Mapping[str, object]
) -> CommandResult[object]:
    """``analyses read``: ``not_found`` for a result that read a private dataset."""
    result = cast(AnalysisResult, envelope.result)
    read = (source.dataset for source in result.inputs)
    refuse_private(result.analysis, read, scope.private)
    return envelope


_ANSWERS: dict[
    str,
    Callable[
        [Scope, CommandResult[object], Mapping[str, object]], CommandResult[object]
    ],
] = {
    "store info": _store_info,
    "pmaxtp read": _pmaxtp_read,
    "stations export": _stations_export,
    "current read": _current_rows,
    "analyses read": _analysis_read,
}
"""How an answer that is no list is reduced to what the instance serves."""
