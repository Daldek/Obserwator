"""What one GUI app holds while it runs, shared by its routes (``request.app.state.gui``)."""

from __future__ import annotations

import secrets
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from obserwator._version import __version__
from obserwator.gui._config import GuiConfig
from obserwator.gui._http import Prebuilt
from obserwator.use_records import UseRecords

if TYPE_CHECKING:
    from obserwator.gui._analyses import Analyses
    from obserwator.gui._feedback import Feedback
    from obserwator.gui._live import CurrentData, Pmaxtp
    from obserwator.gui._root import DataRoot
    from obserwator.gui._traffic import TrafficState
    from obserwator.store.live_tail import LiveTail


@dataclass
class GuiState:
    """
    The parts of a running GUI app.

    Attributes
    ----------
    config : GuiConfig
        The resolved settings.
    root : DataRoot
        The data root, read only.
    analyses : Analyses
        Stored results and computations on request.
    current : CurrentData
        Snapshots of IMGW-PIB's current data.
    pmaxtp : Pmaxtp
        PMAXTP of points.
    tail : LiveTail
        The live tails of the stations' charts in „teraz” (ADR-030's step O6).
    traffic : TrafficState
        Rate limit and daily statistics (Nogat DEV-15.9, DEV-15.11).
    feedback : Feedback
        Reports of „Zgłoś uwagę” (DEV-15.12).
    terms : bytes or None
        The filled ``terms.html`` (DEV-15.7), or None when the deployment is
        not public (no usable ``[nogat.operator]``).
    version : str
        Obserwator's version, the app's version in reports and the session.
    hidden : tuple of Path
        More directories hidden in answers.
    boot : str
        A random token of this run, part of every ETag: an answer cached by a browser
        is made again after a restart, when the server's code may have changed.
    started_at : datetime
        When the app was made, in UTC: the start of the admin panel's „Stan”.
    started : float
        The same moment in monotonic seconds, from which the uptime counts.
    layer : Prebuilt
        The answer of ``api/stations``, built and gzipped once per station layer.
    use_records : UseRecords
        The records of use of the data it serves (Copernicus Marine's licence 2.6,
        ADR-047); in memory only by default (`build_app` gives its file).
    """

    config: GuiConfig
    root: DataRoot
    analyses: Analyses
    current: CurrentData
    pmaxtp: Pmaxtp
    tail: LiveTail
    traffic: TrafficState
    feedback: Feedback
    terms: bytes | None
    version: str = __version__
    hidden: tuple[Path, ...] = field(default_factory=tuple)
    boot: str = field(default_factory=lambda: secrets.token_hex(8))
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    started: float = field(default_factory=time.monotonic)
    layer: Prebuilt = field(default_factory=Prebuilt)
    use_records: UseRecords = field(default_factory=lambda: UseRecords(None))

    def directories(self) -> tuple[Path, ...]:
        """The server's directories hidden in answers (ADR-013 D4): root, own, temporary, working."""
        return (
            self.config.root,
            self.config.gui_dir,
            Path(tempfile.gettempdir()),
            Path.cwd(),
            *self.hidden,
        )
