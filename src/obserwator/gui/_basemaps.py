"""
The base maps of the GUI's map (Nogat DEV-15.15, DEV-18.1; ADR-040).

Nogat's kit lists the base maps every GUI with a map shares in its catalogue
``nogat-basemaps.json``, copied byte for byte into ``gui/web/nogat/`` (DEV-15.6), in its
order: ``openfreemap`` (OpenFreeMap's TileJSON in the kit's grey style, the default),
``gugik-osm`` and ``gugik-ortho`` (GUGiK's OpenStreetMap base map and orthophoto, in
Poland's box, never the default). The setting ``basemaps`` chooses those the map offers,
every entry by default and ``[]`` none, and ``basemap_mirrors`` serves an allowed entry
from the deployment's own copy, the copy's address and origin in the provider's place
(`obserwator.config.Settings`: ``[nogat]``, ``[obserwator]``, ``NOGAT_BASEMAPS``,
``OBSERWATOR_BASEMAPS`` in the order of DEV-18.1).

The deprecated ``gui_basemap_url`` and ``gui_basemap_attribution`` of 3.4 (and their
variables) are translated at start, each with a warning naming the new keys: ``none``,
``off`` or empty mean ``basemaps = []``, OpenFreeMap's address nothing, another address
a copy of ``openfreemap`` in ``basemap_mirrors``; the attribution is ignored, the
catalogue giving every credit. A new key that is set wins over the old one, and the
warning says so.

`resolve_basemaps` gives the page's entries (``basemaps`` of ``api/session``), whose
origins alone the page's CSP names for them (`Basemaps.origins`) and whose blocks the
regulamin keeps (`Basemaps.blocks`); a value it cannot use stops the GUI at start
(``validation_error``, ``details.option`` and ``details.value``). `basemap_problems`
reports both for ``obserwator config show``.
"""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass
from functools import cache
from typing import Any
from urllib.parse import urlsplit

from obserwator.config import Settings
from obserwator.exceptions import ObserwatorValidationError
from obserwator.gui import WEB_DIR
from obserwator.messages import message

CATALOGUE = WEB_DIR / "nogat" / "nogat-basemaps.json"
"""The kit's catalogue of base maps (Nogat kit 1.4.2)."""
OPENFREEMAP = "openfreemap"
"""The entry whose copy another address of the deprecated ``gui_basemap_url`` is."""
OPENFREEMAP_URL = "https://tiles.openfreemap.org/planet"
"""The default of the deprecated ``gui_basemap_url``: the address of ``openfreemap``."""
NO_BASEMAP = frozenset({"", "none", "off"})
"""Values of the deprecated ``gui_basemap_url`` that mean no base map."""
_PORTS = {"http": 80, "https": 443}
"""The schemes of an address, with the port each leaves out of an origin."""
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?")
"""A host name as a browser keeps it in an origin (and a CSP source), or an IPv4 address."""


@cache
def catalogue() -> tuple[dict[str, Any], ...]:
    """
    The entries of the kit's catalogue, in its order.

    Returns
    -------
    tuple of dict
        Each entry as the file has it: ``id``, ``label``, ``kind``, ``url``, ``origin``,
        ``minzoom``, ``maxzoom``, ``bounds``, ``grey``, ``default``, ``credit`` and
        ``blocks`` (Nogat's design/README.md, "Basemaps").
    """
    document = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    return tuple(document["entries"])


def origin(address: str) -> str | None:
    """
    The origin of an http or https address as a browser writes it, or None.

    ``new URL(address).origin``: the scheme, the host in lower case (an IPv6 address in
    brackets) and the port unless it is the scheme's own, so that the page's check of a
    base map's address against its origin (``nogat-basemaps.js``) and the CSP agree.

    Parameters
    ----------
    address : str
        An address of a base map: a TileJSON or a tile template.

    Returns
    -------
    str or None
        The origin; None for another scheme, an address with white space or without a
        host, or a host that is no DNS name or IP address.
    """
    if any(char.isspace() for char in address):
        return None
    try:
        parts = urlsplit(address)
        host, port = parts.hostname, parts.port
    except ValueError:  # a port out of range, a bracket left open
        return None
    if parts.scheme not in _PORTS or not host:
        return None
    if ":" in host:
        try:
            ip = ipaddress.IPv6Address(host)
        except ValueError:
            return None
        # WHATWG's URL writes every piece in hex, an IPv4 address mapped into IPv6 too
        mapped = ip.ipv4_mapped
        written = (
            ip.compressed
            if mapped is None
            else f"::ffff:{int(mapped) >> 16:x}:{int(mapped) & 0xFFFF:x}"
        )
        host = f"[{written}]"
    else:
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None
        if not _HOST.fullmatch(host):
            return None
    shown = "" if port is None or port == _PORTS[parts.scheme] else f":{port}"
    return f"{parts.scheme}://{host}{shown}"


@dataclass(frozen=True)
class Basemaps:
    """
    The base maps a deployment's map offers, and the warnings of their settings.

    Attributes
    ----------
    entries : tuple of dict
        The catalogue's entries ``basemaps`` allows, in its order and shape: the page's
        ``basemaps`` of ``api/session``; the copy of ``basemap_mirrors`` of an entry in
        its provider's place (``url`` and ``origin``).
    notices : tuple of (str, str)
        The warning of each deprecated setting given, with the setting: logged as the
        GUI starts and listed by ``obserwator config show``.
    """

    entries: tuple[dict[str, Any], ...] = ()
    notices: tuple[tuple[str, str], ...] = ()

    @property
    def ids(self) -> tuple[str, ...]:
        """The ids of the entries, in the catalogue's order."""
        return tuple(entry["id"] for entry in self.entries)

    @property
    def origins(self) -> tuple[str, ...]:
        """The origins the page asks for the base maps, each once (the CSP's)."""
        return tuple(dict.fromkeys(entry["origin"] for entry in self.entries))

    @property
    def blocks(self) -> tuple[str, ...]:
        """The regulamin's blocks the entries name, each once (``osm``, ``gugik``)."""
        return tuple(
            dict.fromkeys(block for entry in self.entries for block in entry["blocks"])
        )


def _text(value: object) -> str:
    """A setting's value as an error names it: a text as it is, anything else as Python writes it."""
    return value if isinstance(value, str) else repr(value)


def _unknown(
    option: str, value: str, known: tuple[str, ...]
) -> ObserwatorValidationError:
    return ObserwatorValidationError(
        message(
            "gui.server.unknown_basemap",
            option=option,
            value=value,
            known=", ".join(known),
        ),
        details={"option": option, "value": value},
    )


def _allowed(value: object, known: tuple[str, ...]) -> set[str] | None:
    """
    The ids of ``basemaps``: a list, or ids joined by ``,`` (a variable); None when unset.

    Raises
    ------
    ObserwatorValidationError
        For a value of another type or an id the catalogue does not hold.
    """
    if value is None:
        return None
    if isinstance(value, str):
        ids = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        ids = list(value)
    else:
        raise ObserwatorValidationError(
            message(
                "gui.server.bad_basemaps", value=_text(value), known=", ".join(known)
            ),
            details={"option": "basemaps", "value": _text(value)},
        )
    for basemap in ids:
        if basemap not in known:
            raise _unknown("basemaps", basemap, known)
    return set(ids)


def _mirrors(value: object, known: tuple[str, ...]) -> dict[str, str] | None:
    """
    The copies of ``basemap_mirrors``, an entry's id to an address; None when unset.

    Raises
    ------
    ObserwatorValidationError
        For a value that is no table of ``nogat.toml`` (a variable's text), an id the
        catalogue does not hold or an address that is no http or https URL with a host.
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ObserwatorValidationError(
            message("gui.server.bad_basemap_mirrors", value=_text(value)),
            details={"option": "basemap_mirrors", "value": _text(value)},
        )
    for basemap, address in value.items():
        if basemap not in known:
            raise _unknown("basemap_mirrors", basemap, known)
        if not isinstance(address, str) or origin(address) is None:
            raise ObserwatorValidationError(
                message("gui.server.bad_basemap_mirrors", value=_text(address)),
                details={"option": "basemap_mirrors", "value": _text(address)},
            )
    return dict(value)


def resolve_basemaps(settings: Settings | None = None) -> Basemaps:
    """
    The base maps the settings allow, the deprecated ones translated (ADR-040).

    ``basemaps`` unset allows every entry of the catalogue; ``basemap_mirrors`` puts a
    copy in its entry's place. The deprecated ``gui_basemap_url``, when given: ``none``,
    ``off`` or empty (a variable set and empty included) is ``basemaps = []``, unless
    ``basemaps`` is set; OpenFreeMap's address changes nothing; another address is
    ``basemap_mirrors = { openfreemap = "<address>" }``, unless ``basemap_mirrors`` is
    set. ``gui_basemap_attribution`` is ignored: the catalogue gives every credit. Each
    deprecated setting given adds its notice.

    Parameters
    ----------
    settings : Settings or None, optional
        The settings; read now by default.

    Returns
    -------
    Basemaps
        The page's entries and the notices of the deprecated settings.

    Raises
    ------
    ObserwatorValidationError
        For a value the GUI cannot use: ``basemaps`` not a list of the catalogue's ids
        (or, in a variable, ids joined by ``,``), ``basemap_mirrors`` not a table of
        the catalogue's ids and http or https addresses, ``gui_basemap_url`` neither
        ``none``, ``off``, empty nor an http or https address. ``details.option`` names
        the setting and ``details.value`` the value; the GUI does not start.
    """
    current = Settings() if settings is None else settings
    entries = catalogue()
    known = tuple(entry["id"] for entry in entries)
    allowed = _allowed(current.basemaps, known)
    copies = _mirrors(current.basemap_mirrors, known)
    notices: list[tuple[str, str]] = []
    if current.gui_basemap_url is not None:
        given = current.gui_basemap_url.strip()
        shown = json.dumps(given, ensure_ascii=False)
        if given.lower() in NO_BASEMAP:
            if allowed is None:
                allowed = set()
                text = message("gui.server.basemap_url_none", value=shown)
            else:
                text = message(
                    "gui.server.basemap_url_overridden", value=shown, key="basemaps"
                )
        elif given == OPENFREEMAP_URL:
            text = message("gui.server.basemap_url_default", value=shown)
        elif origin(given) is None:
            raise ObserwatorValidationError(
                message("gui.server.bad_basemap_url", url=given),
                details={"option": "gui_basemap_url", "value": given},
            )
        elif copies is None:
            copies = {OPENFREEMAP: given}
            text = message("gui.server.basemap_url_mirror", value=shown)
        else:
            text = message(
                "gui.server.basemap_url_overridden", value=shown, key="basemap_mirrors"
            )
        notices.append(("gui_basemap_url", str(text)))
    if current.gui_basemap_attribution is not None:
        text = message("gui.server.basemap_attribution_ignored")
        notices.append(("gui_basemap_attribution", str(text)))
    chosen = set(known) if allowed is None else allowed
    page: list[dict[str, Any]] = []
    for entry in entries:
        if entry["id"] not in chosen:
            continue
        item = dict(entry)
        address = (copies or {}).get(entry["id"])
        if address is not None:
            item.update(url=address, origin=origin(address))
        page.append(item)
    return Basemaps(tuple(page), tuple(notices))


def basemap_problems(settings: Settings | None = None) -> list[dict[str, object]]:
    """
    The problems of the base-map settings, for ``obserwator config show`` (DEV-18.6).

    Parameters
    ----------
    settings : Settings or None, optional
        The settings; read now by default.

    Returns
    -------
    list of dict
        ``invalid_basemaps`` for a value that stops the GUI at start (`resolve_basemaps`),
        else ``deprecated_basemap_setting`` for each deprecated setting given: each with
        its ``code``, ``option`` and ``message``.
    """
    try:
        found = resolve_basemaps(settings)
    except ObserwatorValidationError as exc:
        return [
            {
                "code": "invalid_basemaps",
                "option": exc.details.get("option"),
                "message": exc.detail,
            }
        ]
    return [
        {"code": "deprecated_basemap_setting", "option": option, "message": text}
        for option, text in found.notices
    ]
