"""The cards of CAMELS-CZ of a ČHMÚ gauge, in Chromium (ADR-073, ADR-076).

On a root with one station of ČHMÚ and the release cut from the real one
(`tests.unit.camels_cz`), served by an instance that turns CAMELS-CZ on.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from obserwator.attribution import attribution
from obserwator.store import build_catchments, init_store
from tests.e2e.conftest import _start
from tests.unit.camels_cz import (
    LABSKA,
    SPINDLER,
    add_camels_cz,
    chmu_catalog,
    kartograf_store,
)

expect = pytest.importorskip("playwright.sync_api").expect

WAIT = 20_000
INSTANCE = '[obserwator.instance.providers]\nCAMELSCHMU = "visible"\n'


@pytest.fixture(scope="module")
def camels_cz_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The GUI on the CAMELS-CZ root, the provider turned on."""
    base = tmp_path_factory.mktemp("gui-camels-cz")
    config = base / "nogat.toml"
    config.write_text("", encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("NOGAT_CONFIG", str(config))
        patch.setenv("OBSERWATOR_STATE_DIR", str(base / "state"))
        root = init_store(base / "data", kind="data").root
        chmu_catalog(root, {SPINDLER: (15.598237, 50.723228)})
        add_camels_cz(base, root)
    work = tmp_path_factory.mktemp("gui-camels-cz-work")
    with _start(root, work, instance=INSTANCE) as server:
        yield server.url


def test_a_chmu_gauge_shows_the_attributes_and_the_licence(
    open_page: Any, camels_cz_url: str
) -> None:
    page = open_page(f"?station={SPINDLER}&section=camels-cz", base=camels_cz_url)
    card = page.locator('.acc-item[data-section="camels-cz"]')
    card.locator(".acc-body").wait_for(timeout=WAIT)

    expect(card.locator(".acc-title")).to_have_text("Atrybuty zlewni CAMELS-CZ")
    expect(card).to_contain_text("CC BY-NC 4.0")
    figures = card.locator("dl.figures")
    expect(figures).to_contain_text("52,9")
    groups = card.locator("details.camels-group")
    assert groups.evaluate_all("(items) => items.map((i) => i.dataset.group)") == [
        "other",
        "caravan",
        "hydroatlas",
    ]
    # No card of CAMELS-PL on a ČHMÚ station
    expect(page.locator('.acc-item[data-section="camels"]')).to_have_count(0)
    strip = page.locator(".view-foot nogat-sources")
    strip.get_by_role("button", name="Źródła i warunki").click()
    dialog = strip.locator("dialog")
    for line in attribution("camels_cz", "era5_land").attribution:
        expect(dialog).to_contain_text(line)


@pytest.fixture(scope="module")
def catchments_cz_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The GUI on two of ČHMÚ's gauges with their catchments, CAMELS-CZ turned on."""
    base = tmp_path_factory.mktemp("gui-catchments-cz")
    store = kartograf_store(base)
    root = init_store(base / "data", kind="data").root
    chmu_catalog(root, {SPINDLER: (15.6, 50.7), LABSKA: (15.6, 50.6)})
    build_catchments(root, provider="CHMU", kartograf_root=store)
    work = tmp_path_factory.mktemp("gui-catchments-cz-work")
    with _start(root, work, instance=INSTANCE) as server:
        yield server.url


def test_a_chmu_gauge_shows_its_catchment_and_the_gauge_upstream(
    open_page: Any, catchments_cz_url: str
) -> None:
    page = open_page(f"?station={LABSKA}&section=catchment", base=catchments_cz_url)
    card = page.locator('.acc-item[data-section="catchment"]')

    expect(card.locator('[data-part="release"]')).to_contain_text(
        "Granice zlewni: CAMELS-CZ 17769325", timeout=WAIT
    )
    expect(card.locator("dl.figures")).to_contain_text("471,6 km²")
    expect(card.locator('[data-part="files"] a')).to_have_count(2)
    # The map draws it, so the strip names CAMELS-CZ and its licence
    expect(page.locator("nogat-sources")).to_contain_text("CC BY-NC 4.0")
    card.locator(f'[data-part="upstream"] a[data-code="{SPINDLER}"]').click()
    expect(card.locator('[data-part="upstream-none"]')).to_contain_text(
        "wodowskazu CAMELS-CZ", timeout=WAIT
    )
