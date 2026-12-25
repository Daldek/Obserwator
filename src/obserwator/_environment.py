"""
User environment of Obserwator: ``nogat.toml``, ``NOGAT_*`` variables, user directories.

Every setting comes from the first of: the command-line option, the environment
variable ``OBSERWATOR_<KEY>``, the shared variable ``NOGAT_<KEY>`` (only the shared
keys ``data_dir``, ``cache_dir``, ``state_dir``, ``lang``, ``log_level`` and ``basemaps``), the section
``[obserwator]`` of ``nogat.toml``, the section ``[nogat]`` of it (shared keys only, those
and the table ``basemap_mirrors``) and the
built-in default (DEV-18.1, ECO-028). The file is ``nogat.toml`` in
``platformdirs.user_config_path("nogat")`` or the path in ``NOGAT_CONFIG``; it
is read with ``tomllib`` and its absence is no error. Credentials come from key files
(`key_file`) and the environment only, never from ``nogat.toml`` (DEV-13.1, DEV-18.4).
The tables ``gui`` (GUI addresses, DEV-15.4) and ``operator`` (who runs a deployment
open to others, DEV-15.7) of ``[nogat]`` are no settings: the file alone gives them
(`gui_addresses`, `operator`).

`obserwator.config.Settings` (``pydantic-settings``, a core dependency) adds ``.env``
files and the typed settings on top of the same sources; this module needs
neither ``pydantic-settings`` nor the ``nogat`` package.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import platformdirs

APP = "nogat"
TOOL = "obserwator"
PREFIX = "OBSERWATOR_"
SHARED_PREFIX = "NOGAT_"
CONFIG_ENV = "NOGAT_CONFIG"
CONFIG_FILENAME = "nogat.toml"
SHARED_KEYS: tuple[str, ...] = (
    "data_dir",
    "cache_dir",
    "state_dir",
    "lang",
    "log_level",
    "basemaps",
    "basemap_mirrors",
)
"""Keys of ``[nogat]``: the same for every tool of the ecosystem; ``basemaps`` and
``basemap_mirrors`` those of a GUI with a map (Nogat DEV-15.15)."""
SHARED_VARIABLES: tuple[str, ...] = (
    "data_dir",
    "cache_dir",
    "state_dir",
    "lang",
    "log_level",
    "basemaps",
)
"""The shared keys a variable ``NOGAT_<KEY>`` gives too: not ``basemap_mirrors``, a table
that ``nogat.toml`` alone gives."""
CREDENTIAL_KEYS: tuple[str, ...] = (
    "api_key",
    "api_key_file",
    "front_key",
    "front_key_file",
    "store_write_token",
    "store_write_token_file",
    "admin_api_key",
    "admin_api_key_file",
)
"""Keys that ``nogat.toml`` never gives (DEV-18.4): the REST server's run key (``api_key``)
and the keys of its clients (``front_key``, ADR-062), which no variable may hold either
(DEV-13.1), the run key's deprecated name the store write token, the GUI's admin key, and
the file holding each (Nogat DEV-15.13, ADR-025);
`obserwator.config.credential_keys` adds the API key of every provider that needs one."""


@dataclass(frozen=True)
class ConfigFile:
    """
    The user's ``nogat.toml``, read once.

    Attributes
    ----------
    path : pathlib.Path
        Location of the file.
    source : {"default", "NOGAT_CONFIG"}
        Whether ``path`` is the platform default or comes from ``NOGAT_CONFIG``.
    exists : bool
        Whether the file exists.
    sections : Mapping of str to Mapping of str to object
        The tables ``nogat`` and ``obserwator`` (empty when the file is missing or
        unusable); the tables of other tools are not read.
    error : str or None
        Why the file cannot be used (unreadable, invalid TOML, a section that
        is not a table, or a missing file named by ``NOGAT_CONFIG``); None
        when it is usable or simply absent.
    """

    path: Path
    source: str
    exists: bool
    sections: Mapping[str, Mapping[str, Any]]
    error: str | None


def default_data_dir() -> Path:
    """Default ``data_dir``: the user data directory of ``nogat`` (DEV-18.2)."""
    return platformdirs.user_data_path(APP)


def default_cache_dir() -> Path:
    """Default ``cache_dir``: the user cache directory of ``nogat`` (DEV-18.2)."""
    return platformdirs.user_cache_path(APP)


def default_state_dir() -> Path:
    """Default ``state_dir``: the user state directory of ``nogat`` (DEV-18.2)."""
    return platformdirs.user_state_path(APP)


def key_file(name: str) -> tuple[str, Path]:
    """
    The fixed file of a credential: ``<config>/nogat/keys/obserwator-<name>.key``.

    ``<config>/nogat`` is the user configuration directory of ``nogat``, wherever
    ``NOGAT_CONFIG`` names another ``nogat.toml`` (Nogat DEV-13.1).

    Parameters
    ----------
    name : str
        The credential's name: ``api``, the REST server's run key, ``front``, the keys
        of its clients.

    Returns
    -------
    tuple of (str, Path)
        The file as messages and ``config show`` name it, ``keys/obserwator-<name>.key``,
        and its path.
    """
    file = f"{TOOL}-{name}.key"
    return f"keys/{file}", platformdirs.user_config_path(APP) / "keys" / file


def config_file() -> ConfigFile:
    """Read ``nogat.toml`` (the file named by ``NOGAT_CONFIG`` or the default)."""
    explicit = os.environ.get(CONFIG_ENV)
    source = CONFIG_ENV if explicit else "default"
    path = (
        Path(explicit)
        if explicit
        else platformdirs.user_config_path(APP) / CONFIG_FILENAME
    )

    def unusable(error: str | None, *, exists: bool) -> ConfigFile:
        return ConfigFile(path, source, exists, {}, error)

    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        # A missing default file is the normal case; a named one is a mistake.
        return unusable("the file does not exist" if explicit else None, exists=False)
    except (OSError, UnicodeDecodeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else "not UTF-8 text"
        return unusable(f"cannot read the file: {reason or exc}", exists=True)
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return unusable(f"invalid TOML: {exc}", exists=True)
    sections: dict[str, Mapping[str, Any]] = {}
    for name in (APP, TOOL):
        table = document.get(name, {})
        if not isinstance(table, dict):
            return unusable(f"[{name}] is not a table", exists=True)
        sections[name] = table
    return ConfigFile(path, source, True, sections, None)


def gui_addresses() -> dict[str, str]:
    """
    The table ``gui`` of ``[nogat]`` in ``nogat.toml``: GUI addresses (DEV-15.4).

    Returns
    -------
    dict of {str : str}
        Registry name in lower case to the address of that GUI (absolute or a
        path), in the order of the file; entries whose address is not text are
        left out. Empty when the file, the table or a usable entry is missing:
        there are no built-in addresses, and the web pages then draw no app menu.
    """
    table = config_file().sections.get(APP, {}).get("gui")
    if not isinstance(table, dict):
        return {}
    return {
        name.lower(): address
        for name, address in table.items()
        if isinstance(address, str)
    }


OPERATOR_KEYS: tuple[str, ...] = (
    "name",
    "email",
    "terms_effective",
    "processor",
    "processor_transfer",
    "processor_cookie",
    "mail_provider",
    "mail_transfer",
)
"""Keys of ``[nogat.operator]`` (DEV-18.1, DEV-15.7), in the order of the standard."""
OPERATOR_OPTIONAL: frozenset[str] = frozenset(
    {"processor_transfer", "processor_cookie", "mail_transfer"}
)
"""The keys that may be empty or left out (a sentence only some deployments need)."""


@dataclass(frozen=True)
class Operator:
    """
    Who runs a deployment open to others: the table ``operator`` of ``[nogat]``.

    Attributes
    ----------
    values : Mapping of str to str
        Every key of `OPERATOR_KEYS` as text (``terms_effective`` as ``YYYY-MM-DD``;
        an optional key left out as empty text); empty when the table is missing
        or unusable.
    problems : tuple of str
        The keys that are missing, empty (those not in `OPERATOR_OPTIONAL`) or not
        text or a date; empty when the table is usable or simply absent.
    """

    values: Mapping[str, str]
    problems: tuple[str, ...]

    @property
    def usable(self) -> bool:
        """Whether every key has a value: the deployment is open to others."""
        return bool(self.values) and not self.problems


def operator() -> Operator:
    """
    The table ``operator`` of ``[nogat]`` in ``nogat.toml`` (DEV-18.1, DEV-15.7).

    Returns
    -------
    Operator
        Its values as text, or the keys that keep it from being used; a missing
        table gives an empty `Operator` without problems (a deployment run only by
        its operator).
    """
    table = config_file().sections.get(APP, {}).get("operator")
    if table is None:
        return Operator({}, ())
    if not isinstance(table, dict):
        return Operator({}, ("operator",))
    values: dict[str, str] = {}
    problems: list[str] = []
    for key in OPERATOR_KEYS:
        value = table.get(key, "" if key in OPERATOR_OPTIONAL else None)
        if isinstance(value, date) and not isinstance(value, datetime):
            value = value.isoformat()
        if not isinstance(value, str) or (
            key not in OPERATOR_OPTIONAL and not value.strip()
        ):
            problems.append(key)
            continue
        values[key] = value.strip()
    return Operator(values if not problems else {}, tuple(problems))
