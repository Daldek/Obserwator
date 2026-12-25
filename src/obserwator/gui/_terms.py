"""
``terms.html`` of a public GUI: a link to the regulamin, or the operator's own.

The regulamin of the service is on its site (``terms.html`` of the ``obserwator`` address
of ``[nogat.gui]``), and the page links to it. An operator's instance (ADR-025 D9) shows
the Markdown of its ``[obserwator.instance] terms``: `build` makes the page of it (a
Markdown subset; raw HTML is escaped, never passed on) and `fill` keeps the blocks,
between ``<!-- block: <name> -->`` and ``<!-- /block -->`` lines, of the data sources
served, then puts a value, HTML-escaped, for every ``{{name}}``. A field without a value,
or a ``{{`` left, refuses the start.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Mapping
from urllib.parse import urljoin

from obserwator.datasets import providers
from obserwator.exceptions import ObserwatorValidationError
from obserwator.gui._config import GuiConfig
from obserwator.instance import SECTION
from obserwator.messages import message
from obserwator.store.snapshot import served_providers

BLOCKS: tuple[str, ...] = (
    "imgw",
    "imgw-hydro",
    "pmaxtp",
    "chmu",
    "camels-pl",
    "e-obs",
    "pig",
    "cmems",
    "gugik",
    "cuzk",
)
"""The blocks of Obserwator's data sources, the packaged borders of PRG (GUGiK) and
RÚIAN (ČÚZK) among them (ADR-018), CAMELS-PL and E-OBS, whose data CAMELS-PL's
attributes and series derive from (ADR-036), and Copernicus Marine (ADR-047); the
blocks the base maps name join them (``osm``, ADR-040)."""
PROVIDER_BLOCKS: Mapping[str, tuple[str, ...]] = {
    provider.id: tuple(origin.replace("_", "-") for origin in provider.adapter.origins)
    for provider in providers()
}
"""The blocks of each provider's data (the origins of its adapter, ADR-029), dropped
when the deployment does not serve it (`served_providers`)."""
KNOWN_BLOCKS: frozenset[str] = frozenset(
    {
        "imgw",
        "imgw-hydro",
        "pmaxtp",
        "chmu",
        "camels-pl",
        "e-obs",
        "pig",
        "cmems",
        "gugik",
        "cuzk",
        "copernicus",
        "isric",
        "wody-polskie",
        "osm",
    }
)
"""The blocks a regulamin may have."""
PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "service_name",
        "service_url",
        "operator_name",
        "operator_email",
        "terms_effective",
        "processor",
        "processor_transfer",
        "processor_cookie",
        "mail_provider",
        "mail_transfer",
        "software_licence",
        "source_url",
    }
)
"""Every field of a regulamin."""
OPTIONAL: frozenset[str] = frozenset(
    {"processor_transfer", "processor_cookie", "mail_transfer"}
)
"""The only fields whose value may be empty (it must still be given)."""
OPERATOR_FIELDS: Mapping[str, str] = {
    "name": "operator_name",
    "email": "operator_email",
    "terms_effective": "terms_effective",
    "processor": "processor",
    "processor_transfer": "processor_transfer",
    "processor_cookie": "processor_cookie",
    "mail_provider": "mail_provider",
    "mail_transfer": "mail_transfer",
}
"""The field of each key of ``[nogat.operator]``."""
PAGE = "terms.html"
"""The page, on the GUI and on the service's site."""
_FRAME = """<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="nogat/tokens.css">
<link rel="stylesheet" href="css/terms.css">
</head>
<body>
<main class="terms">
{body}
</main>
<footer class="terms-footer">
<a href="{{{{service_url}}}}">{back}</a>
</footer>
</body>
</html>
"""

PLACEHOLDER = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")
BLOCK = re.compile(
    r"^<!-- block: (?P<name>[a-z][a-z0-9-]*) -->\n(?P<body>.*?)^<!-- /block -->\n",
    re.MULTILINE | re.DOTALL,
)


def kept(listed: Iterable[str]) -> set[str]:
    """
    The blocks kept for the ``listed`` ones.

    Parameters
    ----------
    listed : iterable of str
        Names of `KNOWN_BLOCKS`.

    Returns
    -------
    set of str
        The blocks whose lines stay.

    Raises
    ------
    ValueError
        When a name is no block of the terms.
    """
    chosen = set(listed)
    unknown = sorted(chosen - KNOWN_BLOCKS)
    if unknown:
        raise ValueError(
            message("gui.public.terms_unknown_blocks", blocks=", ".join(unknown))
        )
    return chosen


def fill(template: str, values: Mapping[str, str], blocks: Iterable[str]) -> str:
    """
    The template with its blocks chosen and its fields filled, HTML-escaped.

    Parameters
    ----------
    template : str
        What `build` made of a regulamin.
    values : Mapping of str to str
        A value for every field of the template; only those of `OPTIONAL` may be
        empty.
    blocks : iterable of str
        The blocks to keep; every other block goes with its marker lines.

    Returns
    -------
    str
        The filled page.

    Raises
    ------
    ValueError
        On an unknown block, a missing, empty or unknown value, or a ``{{`` left
        after the filling.
    """
    keep = kept(blocks)
    names = set(PLACEHOLDER.findall(template))
    missing = sorted(
        name
        for name in names
        if name not in values
        or (name not in OPTIONAL and not str(values[name]).strip())
    )
    unknown = sorted(set(values) - PLACEHOLDERS)
    if missing or unknown:
        raise ValueError(
            message(
                "gui.public.terms_bad_values",
                missing=", ".join(missing) or "-",
                unknown=", ".join(unknown) or "-",
            )
        )
    text = BLOCK.sub(lambda m: m["body"] if m["name"] in keep else "", template)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = PLACEHOLDER.sub(lambda m: html.escape(str(values[m[1]])), text)
    if "{{" in text:
        raise ValueError(message("gui.public.terms_field_left"))
    return text


def served_blocks(config: GuiConfig) -> tuple[str, ...]:
    """
    The source blocks of the regulamin the deployment keeps (DEV-15.7, ADR-025).

    `BLOCKS`, with those of the base maps the deployment allows (Nogat DEV-15.15,
    ADR-040: ``osm`` with ``openfreemap`` or ``gugik-osm``, ``gugik`` with ``gugik-osm``
    or ``gugik-ortho``, which `BLOCKS` holds for the borders already), without the
    blocks of a provider the deployment does not serve (`PROVIDER_BLOCKS`,
    `served_providers`): on an instance one that is ``off``, without one a provider
    off by default (`ProviderAdapter.served_by_default`: Copernicus Marine, ADR-047),
    and, with ``pmaxtp = "off"``, without ``pmaxtp``. A provider whose catalog joins
    another's stations (CAMELS-PL's of IMGW-PIB's gauges, ADR-036) is served only
    beside that provider. E-OBS's block stays with CAMELS-PL, whose attributes derive
    from E-OBS even while ``e_obs`` is off.
    """
    blocks = tuple(dict.fromkeys((*BLOCKS, *config.basemaps.blocks)))
    instance = config.instance
    served = served_providers(instance)
    dropped = {
        block
        for provider, names in PROVIDER_BLOCKS.items()
        if provider not in served
        for block in names
    }
    if instance is not None and not instance.pmaxtp:
        dropped.add("pmaxtp")
    return tuple(block for block in blocks if block not in dropped)


def _values(config: GuiConfig) -> dict[str, str]:
    """The fields the deployment fills: the project's, ``[nogat.gui]``'s, ``[nogat.operator]``'s."""
    service_url = config.gui.get("obserwator")
    operator = config.operator or {}
    return {
        "service_name": "Obserwator",
        **({"service_url": service_url} if service_url else {}),
        **{
            field: operator.get(key, "")
            for key, field in OPERATOR_FIELDS.items()
            if key in operator or (field in OPTIONAL and config.operator is not None)
        },
        "software_licence": "MIT",
        "source_url": "https://github.com/Daldek/Obserwator",
    }


def terms_page(config: GuiConfig) -> bytes | None:
    """
    ``terms.html`` of the deployment, or None when the GUI is not public.

    Parameters
    ----------
    config : GuiConfig
        The settings: ``operator`` (``[nogat.operator]``), the ``obserwator``
        address of ``gui`` (``[nogat.gui]``), the base maps (their blocks) and the
        instance.

    Returns
    -------
    bytes or None
        The page in UTF-8: the operator's regulamin, else the link to the site's. None
        without a regulamin of the operator's when ``[nogat.operator]`` or the GUI's own
        address is missing.

    Raises
    ------
    ObserwatorValidationError
        When the operator's regulamin cannot be filled for the deployment (a field
        left or without its value: ``[nogat.gui] obserwator``, ``[nogat.operator]``,
        or one the operator writes by hand), ``details.option`` ``instance.terms``:
        the server does not start (fail closed).
    """
    terms = None if config.instance is None else config.instance.terms
    if terms is None:
        address = regulamin_address(config)
        if address is None:
            return None
        text = str(message("gui.public.terms_on_the_site", lang="pl", url=address))
        return fill(build(text), _values(config), ()).encode("utf-8")
    try:
        page = fill(build(terms.text), _values(config), served_blocks(config))
    except ValueError as exc:
        raise ObserwatorValidationError(
            message("instance.terms_unfilled", path=terms.path, reason=str(exc)),
            details={"option": f"{SECTION}.terms", "path": str(terms.path)},
        ) from None
    return page.encode("utf-8")


def regulamin_address(config: GuiConfig) -> str | None:
    """The regulamin on the site a public GUI links to; None when it shows its own or none."""
    service_url = config.gui.get("obserwator")
    own = config.instance is not None and config.instance.terms is not None
    if own or config.operator is None or not service_url:
        return None
    return urljoin(service_url, PAGE)


# --- the page of a regulamin's Markdown -----------------------------------------------

_MARKER = re.compile(r"^<!-- (?:block: (?P<name>[a-z][a-z0-9-]*)|/block) -->$")
_HEADING = re.compile(r"^(?P<level>#{2,3}) (?P<text>.+)$")
_BULLET = re.compile(r"^- (?P<text>.+)$")
_NUMBERED = re.compile(r"^\d+\. (?P<text>.+)$")
_QUOTE = re.compile(r"^> (?P<text>.+)$")
_INLINE = re.compile(
    r"\[(?P<text>[^\]]+)\]\((?P<href>[^)\s]+)\)"
    r"|<(?P<auto>https?://[^>\s]+|\{\{[a-z][a-z0-9_]*\}\})>"
    r"|\*\*(?P<strong>.+?)\*\*"
    r"|`(?P<code>[^`]+)`"
)


def _inline(text: str) -> str:
    """The HTML of one line of text with its inline marks; everything else escaped."""
    out = []
    end = 0
    for m in _INLINE.finditer(text):
        out.append(html.escape(text[end : m.start()], quote=False))
        if m["text"] is not None:
            href = html.escape(m["href"])
            out.append(f'<a href="{href}">{html.escape(m["text"], quote=False)}</a>')
        elif m["auto"] is not None:
            href = html.escape(m["auto"])
            out.append(f'<a href="{href}">{html.escape(m["auto"], quote=False)}</a>')
        elif m["strong"] is not None:
            out.append(f"<strong>{html.escape(m['strong'], quote=False)}</strong>")
        else:
            out.append(f"<code>{html.escape(m['code'], quote=False)}</code>")
        end = m.end()
    out.append(html.escape(text[end:], quote=False))
    return "".join(out)


def build(source: str) -> str:
    """
    The HTML template of a regulamin in a Markdown subset.

    ``#`` to ``###`` headings, paragraphs, ``-`` and ``1.`` lists (a block marker
    inside a list keeps it open), ``>`` quotes with one line per paragraph,
    ``**strong**``, `` `code` ``, ``[text](href)`` and ``<href>``; any other text,
    raw HTML included, is escaped. The ``{{fields}}`` and the block markers stay for
    `fill`.

    Parameters
    ----------
    source : str
        The Markdown, starting with its ``# `` title.

    Returns
    -------
    str
        The page: its head, the body and the footer linking back to the service.

    Raises
    ------
    ValueError
        When the source does not start with a ``# `` title.
    """
    lines = source.splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError(message("gui.public.terms_no_title"))
    title = lines[0][2:]
    body = [f"<h1>{_inline(title)}</h1>"]
    paragraph: list[str] = []
    open_list: str | None = None
    quoting = False

    def close(*, keep_list: bool = False) -> None:
        nonlocal open_list, quoting
        if paragraph:
            body.append(f"<p>{_inline(' '.join(paragraph))}</p>")
            paragraph.clear()
        if quoting:
            body.append("</blockquote>")
            quoting = False
        if open_list and not keep_list:
            body.append(f"</{open_list}>")
            open_list = None

    for line in lines[1:]:
        if _MARKER.match(line):
            close(keep_list=True)
            body.append(line)
        elif not line.strip():
            close()
        elif m := _HEADING.match(line):
            close()
            level = len(m["level"])
            body.append(f"<h{level}>{_inline(m['text'])}</h{level}>")
        elif (m := _BULLET.match(line)) or (m := _NUMBERED.match(line)):
            kind = "ul" if line.startswith("- ") else "ol"
            close(keep_list=open_list == kind)
            if open_list != kind:
                body.append(f"<{kind}>")
                open_list = kind
            body.append(f"<li>{_inline(m['text'])}</li>")
        elif m := _QUOTE.match(line):
            if not quoting:
                close()
                body.append("<blockquote>")
                quoting = True
            body.append(f"<p>{_inline(m['text'])}</p>")
        else:
            if quoting or open_list:
                close()
            paragraph.append(line)
    close()
    return _FRAME.format(
        title=html.escape(title, quote=False),
        body="\n".join(body),
        back=message("gui.public.terms_back", lang="pl"),
    )
