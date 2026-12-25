"""Refresh the Polish GUI guide's PNGs with the demo store and one public PMAXTP point.

Run from the checkout with ``uv run python -m scripts.guide_images``. The map uses
OpenFreeMap; the station series, stored analyses and current readings use the test data.
"""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import Page, sync_playwright

IMAGES = Path(__file__).resolve().parents[1] / "src/obserwator/gui/web/guide/img"
MAP_READY = """() => {
    const map = document.querySelector('.map')?.maplibre;
    return map?.getSource('nogat-basemap') && map.isSourceLoaded('nogat-basemap')
        && map.areTilesLoaded() && !map.isMoving();
}"""


def _capture(page: Page, url: str, output: Path) -> None:
    from tests.e2e.conftest import FIXTURE_STATIONS, PMAXTP_POINT

    code = FIXTURE_STATIONS["hydro"]

    def station(section: str, selector: str) -> None:
        page.goto(f"{url}?station={code}&section={section}")
        welcome = page.get_by_role("button", name="Rozumiem", exact=True)
        page.locator(".station-head").wait_for()
        if welcome.is_visible():
            welcome.click()
        card = page.locator(f'[data-section="{section}"]')
        card.locator(selector).first.wait_for()
        card.locator(".acc-head").evaluate(
            "(el) => el.scrollIntoView({block: 'start'})"
        )

    station("data", ".data-chart svg")
    page.get_by_role("searchbox").fill("Raba")
    page.wait_for_function(MAP_READY)
    page.screenshot(path=output / "screen.png")

    page.goto(f"{url}?view=current")
    page.locator(".view-bar .hint", has_text="Migawka IMGW-PIB z").wait_for()
    page.wait_for_function(MAP_READY)
    page.screenshot(path=output / "current-measurements.png")

    lat, lon = PMAXTP_POINT
    page.goto(f"{url}?view=pmaxtp&lat={lat:.4f}&lon={lon:.4f}")
    page.locator(".pm-table tbody tr").nth(15).wait_for()
    page.wait_for_function(MAP_READY)
    page.screenshot(path=output / "pmaxtp.png")

    panel = page.locator(".view-panel.right")
    station("characteristic", ".table-csv")
    panel.screenshot(path=output / "analysis.png")
    station("download", "a[download]")
    panel.screenshot(path=output / "download.png")

    page.set_viewport_size({"width": 390, "height": 844})
    station("data", ".data-chart svg")
    page.wait_for_function(MAP_READY)
    page.screenshot(path=output / "phone.png")


def _main() -> None:
    # Do not use any operator's settings, data, state or credentials.
    for key in list(os.environ):
        if key.startswith(("NOGAT_", "OBSERWATOR_")):
            del os.environ[key]
    with TemporaryDirectory(prefix="obserwator-guide-") as temporary:
        work = Path(temporary)
        config = work / "nogat.toml"
        config.touch()
        raw = work / "raw"
        os.environ.update(
            NOGAT_CONFIG=str(config),
            OBSERWATOR_STATE_DIR=str(work / "state"),
            OBSERWATOR_RAW_ROOT=str(raw),
        )

        # The provider registry reads its settings when first imported.
        from obserwator.gui._live import Pmaxtp
        from obserwator.testing import build_fixture_store
        from tests.contract.support import build_served_analyses
        from tests.e2e.conftest import _read_only, _start

        root = build_fixture_store(
            raw, data_root=work / "data", variant="complete_pl_cz"
        ).data.root
        build_served_analyses(root)
        _read_only(root)
        output = work / "images"
        output.mkdir()
        try:
            with _start(root, work / "server", basemaps="openfreemap") as server:
                os.environ["NOGAT_CONFIG"] = str(work / "server" / "nogat.toml")
                server.app.state.gui.pmaxtp = Pmaxtp()
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    page = browser.new_page(
                        viewport={"width": 1440, "height": 900},
                        locale="pl-PL",
                        color_scheme="light",
                        timezone_id="Europe/Warsaw",
                    )
                    page.set_default_timeout(15_000)
                    _capture(page, server.url, output)
                    browser.close()
        finally:
            _read_only(root, writable=True)
        for path in sorted(output.iterdir()):
            shutil.copyfile(path, IMAGES / path.name)
            print(f"{path.name}: {path.stat().st_size} bytes")


if __name__ == "__main__":
    _main()
