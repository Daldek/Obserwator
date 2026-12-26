"""
Live check of PIG-PIB's logger table (``mwp_auto`` table 1, ADR-041).

Marked ``live``; the gate leaves it out and ``-m live`` runs it::

    uv run pytest tests/live/test_pig_live.py -m live

One POST: a page of the rows after an ``OBJECTID`` of the interim capture's run of
2026-11-30, with the expected fields. Skipped when the service cannot be
reached.
"""

import httpx
import pytest

from obserwator._client import USER_AGENT
from obserwator.exceptions import ObserwatorConnectionError
from obserwator.fetch import arcgis_query
from obserwator.providers.pl.pig import ADAPTER

pytestmark = pytest.mark.live

TABLE = (
    "https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/hydrogeologia/"
    "mwp_auto/MapServer/1/query"
)
AFTER = 319151203
"""The last OBJECTID of the interim capture's run 2026-11-30T061501Z: rows after it keep
coming."""
FIELDS = {
    "pomiar_id",
    "pa_lokacja_id",
    "mwp_otwor_id",
    "nazwa_punktu",
    "dzien",
    "miesiac",
    "rok",
    "czas_pomiaru",
    "pomiar_nazwa",
    "wartosc_pomiaru",
    "jednostka",
    "OBJECTID",
}


def test_a_page_after_a_recent_objectid_has_the_fields_of_the_plan():
    form = {
        "where": f"OBJECTID > {AFTER}",
        "outFields": "*",
        "orderByFields": "OBJECTID",
        "resultRecordCount": "10",
        "returnGeometry": "false",
        "f": "json",
    }
    with httpx.Client(timeout=60.0, headers={"User-Agent": USER_AGENT}) as client:
        try:
            _, payload = arcgis_query(client, TABLE, form, source=ADAPTER.server_name)
        except ObserwatorConnectionError as exc:
            pytest.skip(f"PIG-PIB's service cannot be reached: {exc}")

    rows = [feature["attributes"] for feature in payload["features"]]
    assert rows, "no row after the watermark"
    assert {field["name"] for field in payload["fields"]} == FIELDS
    assert all(set(row) == FIELDS and row["OBJECTID"] > AFTER for row in rows)
    assert {row["pomiar_nazwa"] for row in rows} <= {
        "Temperature",
        "Air Pressure",
        "Pressure1",
    }
    assert all(
        (row["pomiar_nazwa"], row["jednostka"]) in {("Temperature", "°C")}
        or row["jednostka"] == "bar"
        for row in rows
    )
