"""
REST routes generated from the command catalog (ADR-002 D10).

Every catalog command with a REST method gets one route
``/api/v1/<group>/<name>`` (method and path from the catalog). GET reads
the options from the query string (a list option as repeated parameters or
comma-separated text), POST from a JSON body checked by a model built with
`pydantic.create_model` (``extra="forbid"``, loose JSON kinds: text, number,
list, object). Values are normalized only by `validate_command`; the answer is
the ``obserwator-result/1`` envelope of `run_command` (on POST with ``?check=true``
of `check_command`) with the store root written as ``"."``, or an attachment for
``store export``, ``stations export``, ``series export``, ``analyses export``,
``catchments export`` and ``commands guide``: the text stream, or for a binary format
(Parquet, GeoPackage) the file the export wrote to a private directory outside the
store, removed after the answer is read; ``series hec`` answers its envelope, but its
form ``dss`` the ZIP it wrote there (ADR-045). An attachment of a series, the
stations, the analyses, the catchments or a HEC form is named as the GUI names it
(Nogat DEV-19.21, `obserwator._file_names`): ``obserwator_series_<dataset
key>_<station>``, ``obserwator_stations[_<provider>][_<kind>]``,
``obserwator_analyses_<station>``, ``obserwator_catchment_<station>`` (all of them:
``obserwator_catchments``), ``obserwator_hec_<dataset key>_<station>_<program>``; a
stored unit keeps its name, the guides theirs.

Server rules: the root of a command comes only from the setting of its kind
(ADR-017 D7): ``OBSERWATOR_ROOT`` for the data root (series, catalogs, analyses,
also ``store info`` and ``store list``), ``OBSERWATOR_RAW_ROOT`` for the raw root
(archives, station sources, PMAXTP), which ``series build`` and ``stations build``
also get as ``raw_root`` (503 ``store_unavailable`` when the setting is missing,
relative or unsupported; ``store info`` and ``store list`` answer diagnostically
for an unsupported root); ``version_path`` is a path relative to the root under the
``*/versions/`` directory of the command; ``user_locations_file`` is a file name from
``OBSERWATOR_USER_LOCATIONS_DIR``; ``kartograf_root`` of ``catchments build`` is the
server's Kartograf store (``KARTOGRAF_ROOT``, ADR-037); the ``store sync`` plan is an
``obserwator-plan/1``
object. Server and local options in a request are refused. Writes (POST
without ``?check=true``) need ``OBSERWATOR_STORE_WRITES_ENABLED``, the server's run key
(`obserwator.config.configured_token`: ``keys/obserwator-api.key``, else the file of
``OBSERWATOR_API_KEY_FILE``, read on each write) and a matching ``X-API-Key``
(constant-time comparison) and are checked before the root; without the key the answer
is ``403``, in 4.0.0 ``401`` (Nogat AGI-6.8). Every ``POST`` route writes and is
deprecated: 4.0.0 removes it (`obserwator.api.deprecation`, ADR-061), and until then it
works as before. List commands page by ``limit`` (default and maximum
``OBSERWATOR_API_MAX_LIMIT``) and ``cursor`` (``page.next_cursor`` of the previous
answer). With ``[obserwator.instance]`` every route serves only what the instance
serves (ADR-025, `obserwator.api.instance`): a provider, dataset, version or station
not served is ``not_found`` before any request, a list keeps only the items served
before it is paged. A capture dataset whose publication state is ``private``
(``[obserwator.capture]``, ADR-030 D5) is never served: an option or a ``version``
naming it is ``not_found`` before any request (`obserwator.api.publication`). The
catalog
messages of an answer (notices, texts of failed items) and the texts of a command
with a ``lang`` option are in the language of ``?lang=``, else of
``Accept-Language`` (English by default, AGI-6.4); every answer names it in
``Content-Language`` and adds ``Vary`` when the header decided. The OpenAPI
document is English (AGI-9.2); ``operationId`` is ``x-obserwator.operation_id`` of the
catalog.

Every GET answer carries a strong ETag and the ``Cache-Control`` of its resource class
(`obserwator.api.caching`, ADR-044): ``catalog`` and ``versioned`` a day,
``current_series`` an hour, ``current_data`` the remaining life of the server's cache
(0 when asked live); ``304`` on ``If-None-Match``; a POST answer is ``no-store``. The
commands that ask a provider answer from the server's own cache (`LiveCache`), narrowed to
the request's options and paged as `run_command` pages; ``store sync --check`` alone asks on each
request. On a server for the public (`obserwator.api.front.serves_public`) that one and
``stations find`` without ``source=store`` are ``forbidden`` before the root is looked up.

A successful answer (an envelope ``ok`` or ``partial``, not a plan) of a provider whose
adapter keeps records of use (Copernicus Marine's licence 2.6, ADR-047) is counted in
the server's `obserwator.use_records.UseRecords` (``app.state.use_records``, made by
the lifespan of `obserwator.api.main`), per UTC day and dataset, without anything of
the client.
"""

import hmac
import inspect
import json
import shutil
import tempfile
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal, NoReturn, TypedDict, cast

from anyio import to_thread
from fastapi import APIRouter, Body, Depends, Request, Security
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.security import APIKeyHeader
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    WithJsonSchema,
    create_model,
)
from tuga import Provided

import obserwator
from obserwator._deprecation import FIRST_DAY
from obserwator._file_names import (
    analyses_file_name,
    catchment_file_name,
    hec_file_name,
    series_file_name,
    stations_file_name,
)
from obserwator._jsonable import jsonable
from obserwator.api import publication
from obserwator.api.caching import (
    NO_STORE,
    Caching,
    cached,
    catalog_state,
    pointers,
    series_pointers,
)
from obserwator.api.computing import COMMANDS, Computing, waiting_threads
from obserwator.api.deprecation import DeprecatedRoute
from obserwator.api.errors import PROBLEM_RESPONSES, accept_language, hide_server_paths
from obserwator.api.front import client_of
from obserwator.api.instance import Scope, scope_of, served_instance
from obserwator.api.public import LiveCache, refuse
from obserwator.commands import (
    _NEXT_MAJOR,
    _OLD_COMMANDS,
    _PERIOD_NAMES,
    _current_call,
    _input_schemas,
    _old_input_schemas,
    _root_kind,
    _spec,
    check_command,
    run_command,
    validate_command,
)
from obserwator.config import configured_token, settings
from obserwator.datasets import ArchiveFile, License, ProviderDescriptor, providers
from obserwator.exceptions import (
    ErrorCode,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.messages import Lang, message
from obserwator.models import PMaXTPResult
from obserwator.store import store_info
from obserwator.store.export import _BINARY_FORMATS
from obserwator.store.hec import BINARY_FORMS as _BINARY_FORMS_OF_HEC
from obserwator.store.reader import CATCHMENTS
from obserwator.store.types import (
    CommandOption,
    CommandResult,
    DataCommand,
    Notice,
    Page,
    PlanAction,
    RootKind,
    StorePlan,
)
from obserwator.use_records import UseRecords

__all__ = ["PlanDocument", "PlanItemDocument", "catalog_routes", "router"]

router = APIRouter()

_API_KEY = APIKeyHeader(
    name="X-API-Key",
    scheme_name="StoreWriteToken",
    description="The server's run key (keys/obserwator-api.key of its configuration, "
    "else the file of OBSERWATOR_API_KEY_FILE)",
    auto_error=False,
)
# Store directory of the versions accepted by the version option of each group.
_VERSION_DIRS = {
    "store": "archives",
    "series": "series",
    "pmaxtp": "pmaxtp",
    "analyses": "analyses",
    "catchments": "catchments",
}
# Commands answering diagnostically also for an unsupported store root.
_DIAGNOSTIC = ("store info", "store list")
# The setting of the server's root of each kind (ADR-017 D7).
_VARIABLES: Mapping[RootKind, str] = {
    "data": "OBSERWATOR_ROOT",
    "raw": "OBSERWATOR_RAW_ROOT",
}
# Kartograf's store that ``catchments build`` reads: the server's default one (ADR-037).
_KARTOGRAF_VARIABLE = "KARTOGRAF_ROOT"
_MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "jsonl": "application/x-ndjson",
    "json": "application/json",
    "geojson": "application/geo+json",
    "parquet": "application/vnd.apache.parquet",
    "gpkg": "application/geopackage+sqlite3",
    "zip": "application/zip",
    "agents": "text/markdown; charset=utf-8",
    "agents-md-block": "text/markdown; charset=utf-8",
    "llms": "text/markdown; charset=utf-8",
}
# The file of a binary form of series hec: a HEC-DSS file in a ZIP (ADR-045).
_FORM_FORMATS = dict.fromkeys(_BINARY_FORMS_OF_HEC, "zip")
# File names of the guide streams of commands guide.
_GUIDE_FILES = {
    "agents": "AGENTS.md",
    "llms": "llms.txt",
    "agents-md-block": "AGENTS-block.md",
}
# An example of each stream's attachment name (Nogat DEV-19.21; see `_attachment`).
_ATTACHMENT_EXAMPLES = {
    "series export": "obserwator_series_pl.imgw.hydro_daily_150160180.csv",
    "stations export": "obserwator_stations_chmu_hydro.csv",
    "analyses export": "obserwator_analyses_149190310.json",
    "catchments export": "obserwator_catchment_149190310.geojson",
    "store export": "codz_2024.csv",
    "commands guide": "AGENTS.md",
}
# Option given in REST as an obserwator-plan/1 object instead of a file.
_PLAN = "plan"
# Option chosen by Accept-Language when the request omits it.
_LANG = "lang"
# Loose JSON kinds of POST body fields; `validate_command` normalizes values.
_NUMBER = StrictInt | StrictFloat | StrictStr
_LOOSE_TYPES: dict[str, Any] = {
    "str": StrictStr,
    "choice": StrictStr,
    "path": StrictStr,
    "date": StrictStr,
    "int": _NUMBER,
    "float": _NUMBER,
    "bool": StrictBool | StrictStr,
    "list": list[StrictInt | StrictStr] | StrictStr | StrictInt,
}
# Result dataclasses of obserwator.store.types annotate these names only for type
# checkers; pydantic resolves them from here when it builds the OpenAPI schemas.
_ANNOTATIONS: dict[str, Any] = {
    "ArchiveFile": ArchiveFile,
    "ErrorCode": ErrorCode,
    "License": License,
    "PMaXTPResult": PMaXTPResult,
    "ProviderDescriptor": ProviderDescriptor,
}


class PlanItemDocument(TypedDict):
    """Archive of an ``obserwator-plan/1`` plan."""

    dataset: str
    server_path: str
    url: str
    year: int | None
    month: int | None
    param: str | None
    year_type: Literal["hydrological", "calendar", "none"]
    station_code: str | None
    status: Literal["current", "newer", "missing", "unverifiable", "check_failed"]
    signal: Literal["head", "listing"]
    local_path: str | None
    local_sha256: str | None
    local_observation: str | None
    remote_etag: str | None
    remote_last_modified: str | None
    remote_listed_at: str | None
    content_length: int | None
    error: str | None


class PlanDocument(TypedDict):
    """Plan ``obserwator-plan/1``; ``root`` is ``"."`` in REST answers."""

    schema: Literal["obserwator-plan/1"]
    root: str
    checked_at: datetime
    cancelled: bool
    items: list[PlanItemDocument]
    series_state: dict[str, Literal["current", "outdated", "missing"]]
    actions: list[PlanAction]
    requests: dict[str, int] | None


class _Envelope(BaseModel):
    """Envelope ``obserwator-result/1`` of a catalog command (AGI-4.2)."""

    schema_: Literal["obserwator-result/1"] = Field(alias="schema")
    tool: Literal["obserwator"] = Field(description="Name of the tool")
    version: str = Field(description="Version of the obserwator package")
    command: str = Field(description="Name of the catalog command")
    check: bool = Field(
        description="Whether the result is an obserwator-plan/1 plan (?check=true)"
    )
    status: Literal["ok", "partial", "failed", "cancelled"] = Field(
        description="ok without failures, partial/failed when items of the report failed"
    )
    attribution: list[str] | None = Field(
        None,
        description="The attribution lines the data providers require, verbatim "
        "(present when the result carries, reads or writes provider data; ADR-012)",
    )
    terms_notice: list[str] | None = Field(
        None,
        description="The terms-of-use notice of IMGW-PIB data and the terms that "
        "apply (present with IMGW-PIB data; ADR-012)",
    )
    notices: list[Notice] = Field(
        description="The distinct notices in order of first occurrence (e.g. license_terms)"
    )


@dataclass(frozen=True)
class _Route:
    """
    Catalog command served by one REST route.

    ``name`` is the command as its path has it: an old name of ``spec`` until the
    next major version (AGI-3.20), with ``deprecated`` set.
    """

    spec: DataCommand
    name: str
    deprecated: bool
    group: str
    method: Literal["GET", "POST"]
    path: str
    result_type: str
    schema: Mapping[str, Any]

    @property
    def operation_id(self) -> str:
        return cast(str, self.schema["x-obserwator"]["operation_id"])

    @property
    def params(self) -> tuple[CommandOption, ...]:
        return tuple(option for option in self.spec.options if option.rest == "param")


def _routes() -> tuple[_Route, ...]:
    routes = []
    # The OpenAPI document is machine output: English (AGI-9.2).
    current = cast(list[dict[str, Any]], _input_schemas("en"))
    for schema in (*current, *cast(list[dict[str, Any]], _old_input_schemas("en"))):
        meta = schema["x-obserwator"]
        if meta["rest"] is not None:
            routes.append(
                _Route(
                    _spec(meta["command"]),
                    meta["command"],
                    # Every POST route goes in the next major version (ADR-061).
                    meta["command"] in _OLD_COMMANDS
                    or meta["rest"]["method"] == "POST",
                    meta["group"],
                    meta["rest"]["method"],
                    meta["rest"]["path"],
                    meta["result_type"],
                    schema,
                )
            )
    return tuple(routes)


def catalog_routes() -> list[dict[str, str]]:
    """
    List the REST routes of the command catalog.

    Returns
    -------
    list of dict of str to str
        ``command``, ``method`` and ``path`` of every catalog command with a
        REST route, in catalog order; the routes of old names are left out.
    """
    return [
        {"command": route.spec.name, "method": route.method, "path": route.path}
        for route in _ROUTES
        if route.name not in _OLD_COMMANDS
    ]


# --------------------------------------------------------------------------
# Request options
# --------------------------------------------------------------------------


def _refuse(route: _Route, name: str) -> NoReturn:
    option = next((o for o in route.spec.options if o.name == name), None)
    details: dict[str, object] = {"option": name}
    if option is not None and option.rest == "server":
        detail = message(
            "api.server_sets_option", name=name, variable=_variable(route, name)
        )
    elif option is not None and option.rest == "local":
        detail = message(
            "api.option_command_available_only_locally",
            name=name,
            name_2=route.spec.name,
        )
    elif route.method == "POST":
        detail = message(
            "api.unknown_query_parameter_options_command",
            name=name,
            name_2=route.spec.name,
        )
        details["allowed"] = ["check"]
    else:
        allowed = [option.name for option in route.params]
        detail = message(
            "api.unknown_parameter_command_available",
            name=name,
            name_2=route.spec.name,
            allowed=", ".join(allowed) or message("common.none"),
        )
        details["allowed"] = allowed
    raise ObserwatorValidationError(detail, details=details)


def _query_options(route: _Route, request: Request) -> dict[str, object]:
    """Options of a GET route: list options repeat, other options appear once."""
    params = {
        name: option
        for option in route.params
        for name in (option.name, *option.old_names)
    }
    options: dict[str, object] = {}
    for name, value in request.query_params.multi_items():
        option = params.get(name)
        if option is None:
            _refuse(route, name)
        if option.type == "list":
            cast(list[str], options.setdefault(name, [])).append(value)
        elif name in options:
            raise ObserwatorValidationError(
                message("api.parameter_given_more_than_once", name=name),
                details={"option": name},
            )
        else:
            options[name] = value
    return options


def _check_flag(request: Request) -> bool:
    values = request.query_params.getlist("check")
    if not values:
        return False
    text = values[0].strip().lower()
    if len(values) > 1 or text not in ("true", "false"):
        raise ObserwatorValidationError(
            message("api.parameter_check_given_once_value", values=", ".join(values)),
            details={
                "option": "check",
                "value": values[0],
                "allowed": ["true", "false"],
            },
        )
    return text == "true"


def _forbidden(detail: str, reason: str) -> ObserwatorError:
    return ObserwatorError(detail, code="forbidden", details={"reason": reason})


def _write_access(request: Request, api_key: str | None = Security(_API_KEY)) -> bool:
    """``?check=true`` flag of a POST route; without it the write must be allowed."""
    check = _check_flag(request)
    if check:
        return True
    if not settings.store_writes_enabled:
        raise _forbidden(
            message("api.writing_store_over_rest_disabled"),
            "writes_disabled",
        )
    # Its file is read now: a rotated one needs no restart.
    secret = configured_token() or ""
    if not secret:
        raise _forbidden(
            message("api.writing_store_needs_configured_obserwator"),
            "write_token_missing",
        )
    if api_key is None or not hmac.compare_digest(
        api_key.encode("utf-8"), secret.encode("utf-8")
    ):
        raise _forbidden(message("api.missing_invalid_x_api_key"), "invalid_api_key")
    return False


# --------------------------------------------------------------------------
# Server-side values: root, version, user locations, plan
# --------------------------------------------------------------------------


def _unavailable(detail: str, reason: str) -> ObserwatorStoreError:
    return ObserwatorStoreError(detail, details={"reason": reason})


def _setting(kind: RootKind) -> Path | None:
    """The server's root of ``kind``: ``Settings.root`` or ``Settings.raw_root``."""
    return settings.root if kind == "data" else settings.raw_root


def _configured(kind: RootKind, *, diagnostic: bool = False) -> Path:
    """
    The server's root of ``kind`` (ADR-017 D7); 503 when it is unusable.

    A diagnostic command (``store info``, ``store list``) also gets a root
    that is no supported store.
    """
    variable, root = _VARIABLES[kind], _setting(kind)
    if root is None:
        raise _unavailable(
            message("api.root_not_configured", variable=variable), "not_configured"
        )
    if not root.is_absolute():
        raise _unavailable(
            message("api.root_must_be_absolute", variable=variable), "root_invalid"
        )
    try:
        info = store_info(root)
    except ObserwatorError as exc:
        raise _unavailable(
            message("api.invalid_root", variable=variable, detail=exc.detail),
            "root_invalid",
        ) from exc
    if not info.supported and not diagnostic:
        raise _unavailable(
            message(
                "api.root_unavailable",
                variable=variable,
                problems="; ".join(info.problems),
            ),
            "unsupported",
        )
    return info.root


def _server_root(route: _Route, options: Mapping[str, object]) -> Path | None:
    """The server's root of the command's kind, for a command with a root."""
    if not any(option.name == "root" for option in route.spec.options):
        return None
    source = options.get("source")
    if route.spec.name == "stations find" and not (
        isinstance(source, str) and source.strip() == "store"
    ):
        return None
    return _configured(
        _root_kind(route.spec, options), diagnostic=route.spec.name in _DIAGNOSTIC
    )


def _server_raw_root(route: _Route) -> Path | None:
    """The server's raw root, for a build that reads one (``raw_root``)."""
    if not any(option.name == "raw_root" for option in route.spec.options):
        return None
    return _configured("raw")


def _confine_version(
    route: _Route, root: Path, value: object, scope: Scope | None
) -> None:
    """
    ``version_path`` relative to the root under the command's ``*/versions/``.

    An instance refuses a version of a provider it does not serve, and every server a
    version of a private capture (ADR-030 D5), by the path alone, before the path is
    looked up (`Scope.version`, `obserwator.api.publication.refuse_version`).
    """
    text = value if isinstance(value, str) else ""
    details = {"option": "version_path", "value": text}
    parts = text.split("/")
    if (
        "\\" in text
        or "\0" in text
        or PurePosixPath(text).is_absolute()
        or any(part in ("", ".", "..") for part in parts)
    ):
        raise ObserwatorValidationError(
            message("api.version_must_path_relative_store", text=text),
            details=details,
        )
    kind = _VERSION_DIRS[route.group]
    if len(parts) < 3 or parts[:2] != [kind, "versions"]:
        raise ObserwatorValidationError(
            message(
                "api.version_command_must_lie_under",
                name=route.spec.name,
                kind=kind,
                text=text,
            ),
            details=details,
        )
    if scope is not None:
        scope.version(parts)
    publication.refuse_version(parts)
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ObserwatorValidationError(
                message("api.version_must_not_lead_through", text=text),
                details=details,
            )
        if not path.exists():
            raise ObserwatorStoreError(
                message("api.no_version_store", text=text),
                code="not_found",
                details=details,
            )


def _user_locations(value: object) -> Path:
    """File named by ``user_locations_file`` in ``OBSERWATOR_USER_LOCATIONS_DIR``."""
    directory = settings.user_locations_dir
    if directory is None or not directory.is_absolute() or not directory.is_dir():
        raise _unavailable(
            message("api.server_does_not_provide_user"),
            "user_locations_dir_invalid",
        )
    name = value if isinstance(value, str) else ""
    details = {"option": "user_locations_file", "value": name}
    if name in ("", ".", "..") or "/" in name or "\\" in name or "\0" in name:
        raise ObserwatorValidationError(
            message("api.give_only_name_location_file", name=name),
            details=details,
        )
    path = directory / name
    if path.is_symlink():
        raise ObserwatorValidationError(
            message("api.location_file_must_not_link", name=name), details=details
        )
    if not path.is_file():
        raise ObserwatorStoreError(
            message("api.no_location_file", name=name),
            code="not_found",
            details=details,
        )
    return path


def _scratch() -> Path:
    """New private temporary directory outside the roots of the server."""
    base = Path(tempfile.gettempdir()).resolve()
    for kind, variable in _VARIABLES.items():
        root = _setting(kind)
        if root is not None and root.is_absolute():
            store = root.resolve()
            if base == store or store in base.parents:
                raise ObserwatorError(
                    message("api.temporary_directory_in_root", variable=variable)
                )
    return Path(tempfile.mkdtemp(prefix="obserwator-rest-"))


@contextmanager
def _plan_file(document: object, root: Path, variable: str) -> Iterator[Path]:
    """``obserwator-plan/1`` object of the request written for this root outside it."""
    plan = cast(Mapping[str, object], document)
    if plan.get("root") not in (".", str(root)):
        raise ObserwatorValidationError(
            message("api.plan_concerns_another_root", variable=variable),
            details={"option": "plan", "value": plan.get("root")},
        )
    directory = _scratch()
    try:
        path = directory / "plan.json"
        path.write_text(
            json.dumps({**plan, "root": str(root)}, ensure_ascii=False),
            encoding="utf-8",
        )
        try:
            StorePlan.from_json(path)
        except ObserwatorDataError as exc:
            raise ObserwatorValidationError(
                message("api.invalid_obserwator_plan_1_plan", detail=exc.detail),
                details={"option": "plan"},
            ) from exc
        yield path
    finally:
        shutil.rmtree(directory, ignore_errors=True)


# --------------------------------------------------------------------------
# Dispatch and answers
# --------------------------------------------------------------------------


def _paged(options: dict[str, object]) -> None:
    """REST page size: default and maximum ``OBSERWATOR_API_MAX_LIMIT``."""
    maximum = settings.api_max_limit
    limit = options.get("limit")
    if limit is None:
        options["limit"] = maximum
    elif cast(int, limit) > maximum:
        raise ObserwatorValidationError(
            message(
                "api.option_limit_may_most_obserwator", maximum=maximum, limit=limit
            ),
            details={"option": "limit", "value": limit, "maximum": maximum},
        )


def _stream_format(route: _Route, options: Mapping[str, object]) -> str:
    """Format of a download: the given option or its catalog default; a form's ZIP."""
    form = options.get("form")
    if isinstance(form, str) and form.strip() in _FORM_FORMATS:
        return _FORM_FORMATS[form.strip()]
    default = next(o.default for o in route.spec.options if o.name == "format")
    return cast(str, options.get("format", default))


def _attachment(route: _Route, options: Mapping[str, object]) -> str:
    """
    File name of an exported stream, of a HEC form's ZIP or of a guide (DEV-19.21).

    A series, the stations, a station's analyses and a HEC form are named as the GUI
    names them (`obserwator._file_names`); a unit of the raw root keeps its name in the
    store (DEV-19.5), the guides theirs.
    """
    format_ = _stream_format(route, options)
    if format_ in _GUIDE_FILES:
        return _GUIDE_FILES[format_]
    if route.spec.name == "series hec":
        return hec_file_name(
            _series_dataset(options),
            cast(str, options["station"]),
            cast(str, options["program"]),
            format_,
        )
    if route.spec.name == "series export":
        return series_file_name(
            _series_dataset(options), cast(str, options["station"]), format_
        )
    if route.spec.name == "stations export":
        return stations_file_name(
            cast(str | None, options.get("provider")),
            cast(str | None, options.get("kind")),
            format_,
        )
    if route.spec.name == "analyses export":
        return analyses_file_name(cast(str, options["station"]), None, format_)
    if route.spec.name == "catchments export":
        return catchment_file_name(cast(str | None, options.get("station")), format_)
    version = cast(Path, options["version_path"])
    name = version.name.removesuffix(".meta.json")
    stem = version.parent.name if version.is_dir() else PurePosixPath(name).stem
    return f"{stem}.{format_}"


def _series_dataset(options: Mapping[str, object]) -> str:
    """The dataset of a series export: ``dataset``, else the slug of ``version_path``."""
    dataset = options.get("dataset")
    if dataset is not None:
        return cast(str, dataset)
    # series/versions/<slug>/<label>_<sha8>[/series.json[.meta.json]] below the root.
    parts = Path(cast(str | Path, options["version_path"])).parts
    at = max(
        index
        for index in range(len(parts) - 2)
        if parts[index : index + 2] == ("series", "versions")
    )
    return parts[at + 2]


def _writes_file(route: _Route) -> bool:
    return any(option.name == "output" for option in route.spec.options)


def _binary(route: _Route, options: Mapping[str, object]) -> bool:
    """
    Whether the answer is one binary file: REST writes it, then sends it.

    A stream's Parquet or GeoPackage (``format``), or the ZIP of a HEC-DSS file
    (``form`` of ``series hec``, whose other form answers its envelope). A command
    without ``output`` writes none: ``series columns`` only describes such a file.
    """
    if not _writes_file(route):
        return False
    for name, binary in (("format", _BINARY_FORMATS), ("form", _FORM_FORMATS)):
        value = options.get(name)
        choices = next((o.choices for o in route.spec.options if o.name == name), ())
        if (
            isinstance(value, str)
            and value.strip() in binary
            and value.strip() in choices
        ):
            return True
    return False


@contextmanager
def _binary_file() -> Iterator[Path]:
    """The output of a binary export: a file in a private directory outside the roots."""
    directory = _scratch()
    try:
        yield directory / "export"
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def _download(
    route: _Route,
    envelope: CommandResult[object],
    options: Mapping[str, object],
    root: Path | None,
    lang: Lang,
    data: bytes | None,
) -> Response:
    """The attachment of a stream: its lines, or the bytes of a binary file."""
    notices = hide_server_paths(
        jsonable(envelope.notices, root=root, server=True, lang=lang)
    )
    media_type = _MEDIA_TYPES[_stream_format(route, options)]
    headers = {
        "Content-Disposition": f'attachment; filename="{_attachment(route, options)}"',
        "X-Obserwator-Status": envelope.status,
        "X-Obserwator-Notices": _ascii_json(notices),
        **{
            header: _ascii_json(list(value))
            for header, value in (
                ("X-Obserwator-Attribution", envelope.attribution),
                ("X-Obserwator-Terms-Notice", envelope.terms_notice),
            )
            if value
        },
    }
    if data is not None:
        return Response(data, media_type=media_type, headers=headers)
    lines = cast(Iterator[str], envelope.result)
    return StreamingResponse(
        (line.encode("utf-8") for line in lines),
        media_type=media_type,
        headers=headers,
    )


def _ascii_json(value: object) -> str:
    """A header value: compact JSON with every non-ASCII character escaped."""
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def _respond(
    route: _Route,
    options: dict[str, object],
    *,
    check: bool,
    lang: Lang,
    request: Request,
) -> Response:
    # An instance refuses a route it does not serve before anything else (ADR-025).
    scope = scope_of(route.spec)
    _, current, told = _current_call(route.name, options)
    options = cast("dict[str, object]", current)
    # A server for the public asks no provider on a request (ADR-044, ADR-062).
    refuse(route.spec.name, options)
    root = _server_root(route, options)
    if root is not None:
        options["root"] = root
        if "version_path" in options:
            _confine_version(route, root, options["version_path"], scope)
    raw_root = _server_raw_root(route)
    if raw_root is not None:
        options["raw_root"] = raw_root
    if "user_locations_file" in options:
        options["user_locations_file"] = _user_locations(options["user_locations_file"])
    data: bytes | None = None
    fresh: Provided[CommandResult[object]] | None = None
    with ExitStack() as stack:
        document = options.pop(_PLAN, None)
        if document is not None:
            # Only store sync takes a plan; its root option always yields a root.
            plan = _plan_file(document, cast(Path, root), _variable(route, "root"))
            options[_PLAN] = stack.enter_context(plan)
        binary = not check and _binary(route, options)
        if binary:
            # A binary export has no lines: it writes its file, which is sent.
            options["output"] = stack.enter_context(_binary_file())
        normalized = validate_command(route.spec.name, options=options)
        if scope is not None:
            # After the catalog's normalization, before any request or write.
            scope.guard(normalized)
        # A private capture is no answer of the server's (ADR-030 D5).
        publication.guard(normalized, command=route.spec.name)
        if check:
            envelope: CommandResult[Any] = check_command(
                route.spec.name, options=normalized
            )
        else:
            if route.spec.result == "list":
                _paged(normalized)
            run: Callable[..., CommandResult[object]] = run_command
            kept: Computing = request.app.state.computing
            if kept.answers(route.spec.name, normalized):
                # From the snapshot and within the bounds the server keeps (ADR-065).
                run = partial(kept.run, client=client_of(request))
            if LiveCache.serves(route.spec.name, normalized):
                # From the server's own cache, never one provider request per request.
                live: LiveCache = request.app.state.live
                fresh = live.answer(
                    route.spec.name,
                    normalized,
                    client=client_of(request),
                    keep=None if scope is None else scope.instance.keeps,
                )
                run = partial(LiveCache.narrowed, fresh.value)
            envelope = (
                run(route.spec.name, options=normalized)
                if scope is None
                else scope.run(normalized, run=run)
            )
            if binary and envelope.status != "cancelled":
                data = cast(Path, normalized["output"]).read_bytes()
    if told:
        notices = tuple(dict.fromkeys((*told, *envelope.notices)))
        envelope = replace(envelope, notices=notices)
    if envelope.status == "cancelled":
        raise ObserwatorError(message("api.operation_was_interrupted_without_report"))
    if not check and envelope.status in ("ok", "partial"):
        # Licence 2.6 of Copernicus Marine: what the server served (ADR-047); MCP over
        # HTTP calls this route, so its tool call counts here once.
        records: UseRecords | None = getattr(request.app.state, "use_records", None)
        if records is not None:
            records.record(route.spec.name, normalized)
    # The ``lang`` option of a command wins; else the language of the caller.
    language = cast(Lang, normalized.get(_LANG, lang))
    if (route.spec.result == "stream" or binary) and not check:
        response: Response = _download(
            route, envelope, normalized, root, language, data
        )
    else:
        response = JSONResponse(
            hide_server_paths(envelope.to_json(root=root, server=True, lang=language))
        )
    response.headers["Content-Language"] = language
    if route.method == "POST":
        # A plan or a write is never kept.
        response.headers["Cache-Control"] = NO_STORE
        return response
    return cached(
        request,
        response,
        _caching(route, normalized, root, fresh),
        attribution=envelope.attribution,
        terms_notice=envelope.terms_notice,
        # A file's ETag is of its inputs: a HEC-DSS file holds its time of writing.
        digest_body=not binary,
    )


# The resource classes of the answers of the GET routes (ADR-044 D3).
_CATALOG_CLASS = frozenset(
    {
        "datasets list",
        "datasets files",
        "datasets providers",
        "stations find",
        "stations export",
        "pmaxtp url",
        "commands list",
        "commands schema",
        "commands guide",
        "variables list",
        "series columns",
    }
)
"""Answers made from the registry, the catalog or the current station catalogs."""
_VERSIONED = frozenset(
    {
        "series read",
        "series summary",
        "series export",
        "series hec",
        "analyses list",
        "analyses read",
        "analyses export",
        "catchments list",
        "catchments read",
        "catchments export",
        "pmaxtp read",
        "store export",
    }
)
"""Answers of a stored version: ``versioned`` with ``version_path``, else of the current one."""


def _analyses_slots() -> tuple[str, ...]:
    """The slot of the stored analyses of every provider that has them (ADR-016)."""
    return tuple(
        f"analyses:{owner.key_prefix}.analyses"
        for owner in providers()
        if owner.adapter.joins is None
    )


def _current_inputs(
    name: str, options: Mapping[str, object], root: Path | None
) -> tuple[object, ...]:
    """The current versions an answer without ``version_path`` reads: part of its ETag."""
    if root is None:
        return ()
    group = name.split(" ", 1)[0]
    dataset = options.get("dataset")
    if group == "series" and isinstance(dataset, str):
        return series_pointers(root, dataset)
    if group == "analyses":
        return pointers(root, _analyses_slots())
    if group == "catchments":
        return pointers(root, [item.slot for item in CATCHMENTS.values()])
    return ()


def _caching(
    route: _Route,
    options: Mapping[str, object],
    root: Path | None,
    fresh: Provided[CommandResult[object]] | None,
) -> Caching:
    """
    The resource class of a GET answer and what its ETag is made from (ADR-044).

    An answer of the server's cache is ``current_data`` with the time its provider was
    asked and its remaining life; one asked of a provider for this request
    (``store sync --check``) too, with ``max-age=0``. A stored version read by ``version_path`` is
    ``versioned``, the current one ``current_series`` with the versions it reads;
    the registry's, the catalog's and the station catalogs' answers are ``catalog``
    with the versions of the catalogs (and of the series ``stations export`` names);
    any other is ``current_series``. Each carries the instance's key.
    """
    name = route.spec.name
    instance = served_instance()
    key = None if instance is None else instance.key
    if fresh is not None:
        return Caching("current_data", (key, fresh.fetched_at), int(fresh.remaining))
    store_search = name == "stations find"
    if route.spec.network and not store_search:
        return Caching("current_data", (key,), 0)
    if name in _VERSIONED:
        if options.get("version_path") is not None:
            return Caching("versioned", (key,))
        return Caching("current_series", (key, _current_inputs(name, options, root)))
    if name in _CATALOG_CLASS:
        state: tuple[object, ...] = ()
        if root is not None and name in ("stations find", "stations export"):
            state = catalog_state(
                root,
                cast("str | None", options.get("provider")),
                series=name == "stations export" and bool(options.get("series", True)),
                kind=cast("str | None", options.get("kind")),
            )
        return Caching("catalog", (key, state))
    return Caching("current_series", (key,))


class _Endpoint:
    """
    Endpoint of one catalog route; FastAPI reads the parameters from `__signature__`.

    GET routes take only the request; POST routes also take the generated
    body model and the ``?check=true`` flag resolved by the write guard. The
    texts of the answer are in the language of ``?lang=`` (a command with a
    ``lang`` option) or of ``Accept-Language`` (``Content-Language``, and ``Vary:
    Accept-Language`` when the header decided).
    """

    def __init__(self, route: _Route, body: type[BaseModel] | None) -> None:
        self._route = route
        keyword = inspect.Parameter.KEYWORD_ONLY
        parameters = [inspect.Parameter("request", keyword, annotation=Request)]
        if body is not None:
            parameters += [
                # Optional body (no body = no options) documented as the model.
                inspect.Parameter(
                    "body", keyword, annotation=body, default=Body(default=None)
                ),
                inspect.Parameter(
                    "check", keyword, annotation=bool, default=Depends(_write_access)
                ),
            ]
        self.__signature__ = inspect.Signature(parameters)

    def __call__(
        self, *, request: Request, body: BaseModel | None = None, check: bool = False
    ) -> Response:
        route = self._route
        if route.method == "GET":
            options = _query_options(route, request)
        else:
            for name in request.query_params:
                if name != "check":
                    _refuse(route, name)
            options = {} if body is None else body.model_dump(exclude_unset=True)
        # The texts follow ``?lang=`` (a command with a ``lang`` option), else the
        # ``Accept-Language`` of the request, which a cache must key on.
        header = accept_language(request.headers.get("accept-language"))
        negotiated = _LANG not in options
        if negotiated and any(option.name == _LANG for option in route.params):
            options[_LANG] = header
        response = _respond(route, options, check=check, lang=header, request=request)
        if negotiated:
            response.headers.add_vary_header("Accept-Language")
        return response


class _WaitingEndpoint(_Endpoint):
    """
    Endpoint of a GET route of `obserwator.api.computing.COMMANDS`.

    Such a request may wait long for a computation, a provider or the root, so it waits
    in a thread kept for these routes (`waiting_threads`): the threads of every other
    route stay free.
    """

    async def __call__(self, *, request: Request) -> Response:  # type: ignore[override]
        return await to_thread.run_sync(
            partial(super().__call__, request=request), limiter=waiting_threads()
        )


# --------------------------------------------------------------------------
# Route generation and OpenAPI
# --------------------------------------------------------------------------


def _variable(route: _Route, name: str) -> str:
    """The setting of the server option ``name``: a root's, or Kartograf's store's."""
    if name == "kartograf_root":
        return _KARTOGRAF_VARIABLE
    kind: RootKind = "raw" if name == "raw_root" else _root_kind(route.spec, {})
    return _VARIABLES[kind]


def _server_options(route: _Route) -> list[str]:
    """Every option the server sets, with its setting: ``root (OBSERWATOR_ROOT)``."""
    return [
        f"{option.name} ({_variable(route, option.name)})"
        for option in route.spec.options
        if option.rest == "server"
    ]


def _option_schema(route: _Route, option: CommandOption) -> dict[str, Any]:
    """JSON Schema of an option as the REST route accepts it."""
    schema = dict(route.schema["properties"][option.name])
    if option.name == "version_path":
        kind = _VERSION_DIRS[route.group]
        schema["description"] = (
            f"{schema['description']}. REST: only a path relative to the server's "
            f"root ({_variable(route, 'root')}) under {kind}/versions/"
        )
    elif option.name == "user_locations_file":
        schema = {
            "type": "string",
            "minLength": 1,
            "description": "Name of a CSV file station_code,latitude,longitude[,source] "
            "in the directory OBSERWATOR_USER_LOCATIONS_DIR of the server",
        }
    elif option.name == _PLAN:
        schema = {
            "type": "object",
            "description": "The obserwator-plan/1 plan (the result of ?check=true) "
            'with root "." (instead of datasets, years, '
            "months and stations)",
        }
    elif option.name == "limit":
        maximum = settings.api_max_limit
        schema.update(default=maximum, maximum=maximum)
        schema["description"] = (
            f"{schema['description']} (default and at most OBSERWATOR_API_MAX_LIMIT)"
        )
    return schema


_KEPT_CURRENT = (
    "again after 600 s; while it does not answer, the last answer is served for an hour "
    "at most, with the notice current_data_kept."
)
_KEPT_TEXTS = {
    "pmaxtp fetch": "a point's answer is kept for a day, then read from the raw root or "
    "the answers kept by grid cell. A server for the public (one with clients' keys, or "
    "OBSERWATOR_API_PUBLIC) rounds the point to four decimals.",
    "series subdaily": "for the hours after the stored ones at most once in 600 s for a "
    "station.",
}
"""How long the server keeps what a command asks a provider for (`LiveCache`)."""


def _description(route: _Route) -> str:
    lines = [cast(str, route.schema["description"])]
    rules = cast(list[str], route.schema["x-obserwator"]["rules"])
    if rules:
        lines += ["", "Rules:", *(f"- {rule}" for rule in rules)]
    server = _server_options(route)
    if server:
        lines += ["", f"The server sets {' and '.join(server)}."]
    if route.method == "POST":
        lines += [
            "",
            f"Deprecated: 4.0.0, not before {FIRST_DAY}, "
            f"removes this route. Run `obserwator {route.spec.name}` or the Python "
            f"function `{route.spec.function}` on the computer that keeps the store.",
            "",
            "Writing needs OBSERWATOR_STORE_WRITES_ENABLED and the server's run key in "
            "the header X-API-Key; ?check=true returns the obserwator-plan/1 plan "
            "without writing and without a key. A missing or wrong key is 403 "
            "forbidden, from 4.0.0 401 unauthorized. A server for the public (one with "
            "clients' keys, or OBSERWATOR_API_PUBLIC) refuses this route, ?check=true "
            "included (403 forbidden).",
        ]
    elif route.spec.name in ("stations find", "store check"):
        lines += [
            "",
            "A server for the public (one with clients' keys, or OBSERWATOR_API_PUBLIC) "
            "asks no provider for a request: it refuses this command (403 forbidden)"
            + (
                " unless source=store. Any other keeps the answer of source=live a day."
                if route.spec.name == "stations find"
                else "."
            ),
        ]
    elif route.spec.network:
        lines += [
            "",
            "The server asks the provider once for all its clients "
            "(Cache-Control max-age: how long the answer still holds): "
            + _KEPT_TEXTS.get(route.spec.name, _KEPT_CURRENT),
        ]
    return "\n".join(lines)


def _pascal(route: _Route) -> str:
    """Name of the OpenAPI component models of a route, from the command name."""
    words = route.name.replace("-", " ").split()
    return "".join(word.capitalize() for word in words)


def _body_field(route: _Route, option: CommandOption) -> tuple[Any, None]:
    """Loose, optional body field documented by the catalog schema of the option."""
    loose = dict[str, Any] if option.name == _PLAN else _LOOSE_TYPES[option.type]
    return Annotated[loose | None, WithJsonSchema(_option_schema(route, option))], None


def _body_model(route: _Route) -> type[BaseModel]:
    names = [option.name for option in route.params]
    schema = route.schema
    extra: dict[str, Any] = {}
    required = [name for name in schema.get("required", ()) if name in names]
    if required:
        extra["required"] = required
    if "oneOf" in schema:
        extra["oneOf"] = [
            {"required": [name for name in group["required"] if name in names]}
            for group in schema["oneOf"]
        ]
    if "dependentRequired" in schema:
        extra["dependentRequired"] = schema["dependentRequired"]
    fields: dict[str, Any] = {
        option.name: _body_field(route, option) for option in route.params
    }
    for option in route.params:
        for old in option.old_names:
            loose: Any = _LOOSE_TYPES[option.type]
            documented = WithJsonSchema(_old_schema(route, option, old))
            fields[old] = Annotated[loose | None, documented], None
    return create_model(
        f"{_pascal(route)}Body",
        __config__=ConfigDict(extra="forbid", json_schema_extra=extra or None),
        __doc__=f"JSON body of the command {route.spec.name}; the server inserts "
        f"{' and '.join(_server_options(route))}.",
        **fields,
    )


def _result_type(route: _Route) -> Any:
    """Annotation of the envelope ``result`` (``None`` for a cancelled run)."""
    name = route.result_type
    if name == "StorePlan":
        result: Any = PlanDocument
    elif name == "str":
        result = str
    elif name == "dict":
        result = dict[str, Any]
    else:
        result = getattr(obserwator, name)
    if route.spec.result == "list":
        result = list[result]
    if route.method == "POST":
        result = result | PlanDocument
    return result | None


def _response_model(route: _Route) -> type[BaseModel]:
    fields: dict[str, Any] = {
        "result": (
            _result_type(route),
            Field(description=f"Result of the function {route.spec.function}"),
        )
    }
    if route.spec.result == "list":
        fields["page"] = (
            Page | None,
            Field(None, description="Paging: total, next_cursor, truncated"),
        )
    model = create_model(
        f"{_pascal(route)}Result",
        __base__=_Envelope,
        __doc__=f"Envelope obserwator-result/1 of the command {route.spec.name}",
        **fields,
    )
    model.model_rebuild(_types_namespace=_ANNOTATIONS)
    return model


def _parameters(route: _Route) -> list[dict[str, Any]]:
    required = route.schema.get("required", ())
    parameters = []
    for option in route.params:
        parameter: dict[str, Any] = {
            "name": option.name,
            "in": "query",
            "required": option.name in required,
            "schema": _option_schema(route, option),
        }
        if option.type == "list":
            parameter.update(style="form", explode=True)
        parameters.append(parameter)
        parameters += [
            {
                **parameter,
                "name": name,
                "required": False,
                "deprecated": True,
                "schema": _old_schema(route, option, name),
            }
            for name in option.old_names
        ]
    return parameters


def _old_schema(route: _Route, option: CommandOption, name: str) -> dict[str, Any]:
    """The schema of an option's old name, which says what to use instead."""
    text = f"Deprecated: use {option.name}; {_NEXT_MAJOR} removes this name"
    if name in _PERIOD_NAMES:  # an end of a period: a number, not the period
        return {"type": "integer", "description": text}
    return {**_option_schema(route, option), "description": text, "deprecated": True}


def _add_route(route: _Route) -> None:
    responses = dict(PROBLEM_RESPONSES)
    extra: dict[str, Any] = {}
    body = None
    if route.method == "GET":
        extra["parameters"] = _parameters(route)
    else:
        body = _body_model(route)
    if route.spec.result == "stream":
        responses[200] = {
            "description": "The data (an attachment: text lines, or the file of a "
            "binary format such as Parquet or GeoPackage) with the headers "
            "X-Obserwator-Status and "
            "X-Obserwator-Notices and, for data of a provider, X-Obserwator-Attribution "
            "and X-Obserwator-Terms-Notice (JSON arrays of the lines, non-ASCII "
            "escaped; the data carry them too)",
            "content": {
                _MEDIA_TYPES[name]: {
                    "schema": {"type": "string", "format": "binary"}
                    if name in _BINARY_FORMATS
                    else {"type": "string"}
                }
                for name in route.schema["properties"]["format"]["enum"]
            },
            "headers": {
                "Content-Disposition": {
                    "description": "attachment; the file name of a series, the "
                    "stations, a station's analyses or the catchments follows Nogat "
                    "DEV-19.21: obserwator_series_<dataset key>_<station>.<format>, "
                    "obserwator_stations[_<provider acronym>][_<kind>].<format>, "
                    "obserwator_analyses_<station>.<format>, "
                    "obserwator_catchment_<station>.<format> (all of them: "
                    "obserwator_catchments.<format>); a stored unit keeps its "
                    "name in the store, a guide is AGENTS.md or llms.txt",
                    "schema": {"type": "string"},
                    "example": "attachment; "
                    f'filename="{_ATTACHMENT_EXAMPLES[route.spec.name]}"',
                }
            },
        }
    elif _writes_file(route) and any(o.name == "form" for o in route.spec.options):
        # series hec: its envelope, or with form=dss the ZIP it wrote (ADR-045).
        responses[200] = {
            "description": "The envelope; with form=dss instead the ZIP of one "
            "HEC-DSS file and ATTRIBUTION.txt, an attachment with the headers "
            "X-Obserwator-Status, X-Obserwator-Notices, X-Obserwator-Attribution and "
            "X-Obserwator-Terms-Notice (JSON arrays, non-ASCII escaped)",
            "content": {
                _MEDIA_TYPES["zip"]: {"schema": {"type": "string", "format": "binary"}}
            },
            "headers": {
                "Content-Disposition": {
                    "description": "form=dss: attachment; the file name follows "
                    "Nogat DEV-19.21: obserwator_hec_<dataset key>_<station>_"
                    "<program>.zip",
                    "schema": {"type": "string"},
                    "example": "attachment; filename="
                    '"obserwator_hec_pl.imgw.hydro_daily_149190310_ras.zip"',
                }
            },
        }
    waits = route.spec.name in COMMANDS
    router.add_api_route(
        route.path,
        _WaitingEndpoint(route, None) if waits else _Endpoint(route, body),
        methods=[route.method],
        name=route.operation_id,
        operation_id=route.operation_id,
        tags=[route.group],
        summary=route.name,
        description=_description(route),
        response_model=None
        if route.spec.result == "stream"
        else _response_model(route),
        response_class=StreamingResponse
        if route.spec.result == "stream"
        else JSONResponse,
        responses=responses,
        openapi_extra=extra or None,
        deprecated=route.deprecated or None,
        route_class_override=DeprecatedRoute if route.deprecated else None,
    )


_ROUTES = _routes()
for _route in _ROUTES:
    _add_route(_route)
