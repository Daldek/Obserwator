"""The settings of one GUI app, resolved once when the app is created (ADR-013)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from obserwator import _environment as environment
from obserwator.config import (
    Settings,
    check_credentials,
    check_root_layout,
    store_root,
)
from obserwator.datasets import check_provider_files
from obserwator.gui._basemaps import Basemaps, resolve_basemaps
from obserwator.instance import Instance, load_instance


@dataclass(frozen=True)
class GuiConfig:
    """
    What one GUI app serves and where it keeps its own files.

    Attributes
    ----------
    root : Path
        Obserwator's data root, read only.
    gui_dir : Path
        ``<data_dir>/obserwator``: the GUI's statistics (``stats.jsonl``) and reports
        of „Zgłoś uwagę” (``feedback.jsonl``), Nogat DEV-15.11 and DEV-15.12; never
        under ``root`` (`writes_own_files`). Its logs are not there but in
        ``<state_dir>/obserwator/logs`` (`obserwator.config.Settings.log_dir`).
    request_limit, request_window : int
        At most ``request_limit`` counted requests of one client address in
        ``request_window`` seconds (Nogat DEV-15.9).
    pmaxtp_limit, pmaxtp_total_limit : int
        At most this many new points of PMAXTP of one client, and of all clients, in
        ``request_window`` seconds; a point kept in memory is not counted.
    analyses_queue : int
        At most this many computations of a person's choices waiting, half of them of
        one client.
    feedback_daily_limit, feedback_max_mb : int
        At most this many reports of all clients in a UTC day, and the largest
        ``feedback.jsonl``.
    allowed_hosts : tuple of str
        More names the GUI answers to, beside ``localhost``, any IP address and the
        hosts of ``gui``.
    gui : Mapping of str to str
        The deployment's ``[nogat.gui]`` table (DEV-15.4).
    operator : Mapping of str to str or None
        The deployment's ``[nogat.operator]`` table when it is usable: the GUI is
        public and serves ``terms.html`` (DEV-15.7); None otherwise.
    basemaps : Basemaps
        The base maps the map offers, in the catalogue's order (`resolve_basemaps`,
        ADR-040), and the warnings of the deprecated settings translated into them;
        none by default: the packaged borders are the map's background.
    instance : Instance or None
        The deployment's ``[obserwator.instance]``, checked (ADR-025): what the GUI
        serves, its featured provider, area, start view, title, logo and regulamin.
        Without the section the servers' own filter (`load_instance`, ADR-034): an
        undeclared instance that leaves out the providers off by default; None only
        while no provider is off by default (everything is served, as before).
    """

    root: Path
    gui_dir: Path
    request_limit: int
    request_window: int
    gui: Mapping[str, str]
    operator: Mapping[str, str] | None
    basemaps: Basemaps = Basemaps()
    instance: Instance | None = None
    pmaxtp_limit: int = 30
    pmaxtp_total_limit: int = 120
    analyses_queue: int = 32
    feedback_daily_limit: int = 200
    feedback_max_mb: int = 10
    allowed_hosts: tuple[str, ...] = ()

    @property
    def writes_own_files(self) -> bool:
        """
        Whether the GUI may write its own files: ``gui_dir`` and ``root`` are apart.

        ``<data_dir>/obserwator`` is both the GUI's directory and the default data root
        (ADR-017; the default raw root, ``<data_dir>/obserwator-raw``, lies beside it and
        the GUI never reads it), and the server never writes under the root it serves
        (ADR-013 D16): when one of the two directories is the other or holds it, the GUI
        writes none of its files.
        """
        return not _overlap(self.gui_dir, self.root)

    @classmethod
    def resolve(cls, *, root: Path | None = None) -> GuiConfig:
        """
        Read the settings now (DEV-18.1): options, environment, ``nogat.toml``.

        Parameters
        ----------
        root : Path or None, optional
            The data root; None takes the default data root of the CLI
            (`store_root`: ``OBSERWATOR_ROOT``, ``[obserwator] root``, else
            ``<data_dir>/obserwator``; ADR-017).

        Returns
        -------
        GuiConfig
            The resolved settings.

        Raises
        ------
        ObserwatorError
            ``validation_error`` for an unusable setting: a provider file of
            ``nogat.toml`` that cannot be used (`check_provider_files`, ADR-033), the
            base maps (`resolve_basemaps`), any problem of ``[obserwator.instance]``
            (`load_instance`) and, with that section, a weak admin key
            (`check_credentials`) or an operator's regulamin the deployment cannot
            fill; ``store_unavailable`` for a data root of a layout this version does
            not read (`check_root_layout`). The server does not start (ADR-025 D1,
            D10, D11).
        """
        check_provider_files()
        settings = Settings()
        chosen = (
            root if root is not None else store_root(kind="data").root
        ).expanduser()
        basemaps = resolve_basemaps(settings)
        instance = load_instance()
        check_root_layout(chosen.absolute())
        # The strict checks belong to an operator's declared section, not to the
        # filter of the providers off by default (ADR-034).
        if instance is not None and instance.declared:
            check_credentials("admin", strict=True)
        operator = environment.operator()
        config = cls(
            root=chosen.absolute(),
            gui_dir=(settings.data_dir / environment.TOOL).expanduser().absolute(),
            request_limit=settings.request_limit,
            request_window=settings.request_window,
            gui=environment.gui_addresses(),
            operator=dict(operator.values) if operator.usable else None,
            basemaps=basemaps,
            instance=instance,
            pmaxtp_limit=settings.pmaxtp_limit,
            pmaxtp_total_limit=settings.pmaxtp_total_limit,
            analyses_queue=settings.analyses_queue,
            feedback_daily_limit=settings.feedback_daily_limit,
            feedback_max_mb=settings.feedback_max_mb,
            allowed_hosts=tuple(settings.allowed_hosts),
        )
        if instance is not None and instance.terms is not None:
            from obserwator.gui import WEB_DIR
            from obserwator.gui._terms import terms_page

            terms_page(config, WEB_DIR)  # one the deployment cannot fill: no start
        return config


def _overlap(first: Path, second: Path) -> bool:
    """Whether two directories are one or one holds the other, also through symbolic links."""
    return any(
        one == other or one in other.parents or other in one.parents
        for one, other in ((first, second), (first.resolve(), second.resolve()))
    )
