"""
A table of the station panel as a CSV file: ``POST api/files/table/{code}``.

The page sends the cells; the server names the file (`table_file_name`) and adds the
lines of the analyses or datasets the table names, as every other CSV of Obserwator.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json

import pytest

import obserwator
from obserwator.attribution import Attribution, attribution, dataset_origins
from obserwator.gui import _tables
from obserwator.gui._http import GuiError
from obserwator.gui._tables import (
    BODY_MAX_BYTES,
    FILE_MAX_BYTES,
    MAX_ROWS,
    parse_table,
    table_csv,
)
from tests.unit.gui.conftest import HYDRO, METEO

SAME_SITE = {"Sec-Fetch-Site": "same-origin", "Content-Type": "application/json"}
WINTERS = {
    "table": "snow-winters",
    "analyses": ["snow"],
    "columns": ["winter", "year", "complete", "cover_days", "max_depth_cm", "max_date"],
    "rows": [
        ["2006/07", 2007, True, 31.0, 23.0, "2007-01-26"],
        ["2005/06", 2006, False, None, 0.00001, None],
    ],
}


def parsed(data: bytes | str) -> list[list[str]]:
    text = data.decode("utf-8") if isinstance(data, bytes) else data
    return list(csv.reader(io.StringIO(text, newline="")))


def problem(answer, status, code):
    assert answer.status_code == status, answer.text
    body = answer.json()
    assert body["schema"] == "obserwator-error/1"
    assert body["code"] == code
    return body


def summary_lines(root, station, analysis) -> Attribution:
    (found,) = [
        item
        for item in obserwator.list_analyses(root=root, station=station)
        if item.analysis == analysis
    ]
    return Attribution(found.attribution, found.terms_notice)


# --- the CSV --------------------------------------------------------------------------


def test_the_csv_carries_the_lines_one_per_cell_from_the_first_row_down():
    lines = Attribution(("S", "P"), ("RD",))

    rows = parsed(table_csv(["a"], [[1], [2], [3]], lines))

    assert rows == [
        ["a", "attribution", "terms_notice"],
        ["1", "S", "RD"],
        ["2", "P", ""],
        ["3", "", ""],
    ]


def test_a_table_shorter_than_its_lines_keeps_the_rest_in_its_last_row():
    lines = Attribution(("S", "P", "M"), ("RD", "RH"))

    rows = parsed(table_csv(["a"], [[1], [2]], lines))

    assert rows[1:] == [["1", "S", "RD"], ["2", "P\nM", "RH"]]


def test_numbers_have_a_decimal_dot_no_exponent_and_no_value_is_an_empty_cell():
    text = table_csv(
        ["int", "float", "small", "big", "bool", "none"],
        [[2007, 23.5, 0.00001, 1.5e20, False, None]],
        Attribution(),
    )

    assert parsed(text)[1][:6] == [
        "2007",
        "23.5",
        "0.00001",
        "150000000000000000000",
        "false",
        "",
    ]
    assert text.endswith("\r\n")
    assert text.startswith("int,float,small,big,bool,none,attribution,terms_notice\r\n")


def test_a_text_with_a_comma_a_quote_or_a_line_break_is_quoted():
    text = table_csv(
        ["name, unit", "note"], [['Q "max"', "a\nb"]], Attribution(("S",), ())
    )

    assert text.splitlines()[0] == '"name, unit",note,attribution,terms_notice'
    assert parsed(text)[1] == ['Q "max"', "a\nb", "S", ""]


# --- the body -------------------------------------------------------------------------


def body(**changes) -> bytes:
    return json.dumps({**WINTERS, **changes}).encode("utf-8")


def test_a_table_is_read_with_its_sources_each_once():
    table = parse_table(body(analyses=["snow", "snow"], datasets=[]))

    assert table.table == "snow-winters"
    assert table.analyses == ("snow",)
    assert table.datasets == ()
    assert table.columns == tuple(WINTERS["columns"])
    assert table.rows[1] == ("2005/06", 2006, False, None, 0.00001, None)


@pytest.mark.parametrize(
    ("given", "option"),
    [
        ({"table": "snow winters"}, "table"),
        ({"table": "../snow"}, "table"),
        ({"table": "-snow"}, "table"),
        ({"table": "x" * 81}, "table"),
        ({"analyses": [], "datasets": []}, "analyses"),
        ({"analyses": "snow"}, "analyses"),
        ({"datasets": [1]}, "datasets"),
        ({"columns": []}, "columns"),
        ({"columns": ["a", "a", "b", "c", "d", "e"]}, "columns"),
        ({"columns": ["a", "b", "c", "d", "e", "attribution"]}, "columns"),
        ({"rows": []}, "rows"),
        ({"rows": [[1, 2]]}, "rows"),
        ({"rows": [[1, 2, 3, 4, 5, {"a": 1}]]}, "rows"),
        ({"rows": [[1, 2, 3, 4, 5, "x" * 2001]]}, "rows"),
        ({"rows": [[1, 2, 3, 4, 5, 6]] * (MAX_ROWS + 1)}, "rows"),
    ],
)
def test_a_table_not_as_described_is_refused_naming_its_field(given, option):
    with pytest.raises(GuiError) as refused:
        parse_table(body(**given))

    assert refused.value.code == "validation_error"
    assert refused.value.details["option"] == option


@pytest.mark.parametrize(
    "given",
    [
        b"[1]",
        b'{"table": "a", "columns": ["a"], "rows": [[NaN]], "analyses": ["snow"]}',
        b"\xff",
        json.dumps({**WINTERS, "extra": 1}).encode(),
        json.dumps({"table": "a", "analyses": ["snow"]}).encode(),
    ],
)
def test_a_body_that_is_no_table_is_refused(given):
    with pytest.raises(GuiError) as refused:
        parse_table(given)

    assert refused.value.code == "validation_error"


# --- the route ------------------------------------------------------------------------


def test_a_table_of_a_stored_analysis_is_named_by_the_server_with_its_lines(
    make_client, stored_root
):
    client = make_client(stored_root)

    answer = client.post(f"/api/files/table/{METEO}", json=WINTERS, headers=SAME_SITE)

    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "text/csv; charset=utf-8"
    assert answer.headers["content-disposition"] == (
        f'attachment; filename="obserwator_table_{METEO}_snow-winters.csv"; '
        f"filename*=UTF-8''obserwator_table_{METEO}_snow-winters.csv"
    )
    lines = summary_lines(stored_root, METEO, "snow")
    assert lines.attribution  # IMGW-PIB's lines, derived from the inputs
    assert answer.content == table_csv(
        WINTERS["columns"], WINTERS["rows"], lines
    ).encode("utf-8")
    rows = parsed(answer.content)
    assert rows[0][-2:] == ["attribution", "terms_notice"]
    assert rows[1][:3] == ["2006/07", "2007", "true"]


def test_a_table_of_a_series_carries_the_lines_of_its_dataset(client):
    table = {
        "table": "data-pl.imgw.hydro_daily-Q-monthly",
        "datasets": ["pl.imgw.hydro_daily"],
        "columns": ["month", "Q_mean [m3/s]"],
        "rows": [["2020-01", 1.25]],
    }

    answer = client.post(f"/api/files/table/{HYDRO}", json=table, headers=SAME_SITE)

    assert answer.status_code == 200, answer.text
    lines = attribution(*dataset_origins("pl.imgw.hydro_daily"))
    assert parsed(answer.content)[1] == [
        "2020-01",
        "1.25",
        "\n".join(lines.attribution),
        "\n".join(lines.terms_notice),
    ]


def test_an_analysis_not_stored_or_a_series_the_station_lacks_is_404(
    make_client, stored_root
):
    client = make_client(stored_root)

    analysis = client.post(
        f"/api/files/table/{METEO}",
        json={**WINTERS, "analyses": ["characteristic.Q"]},
        headers=SAME_SITE,
    )
    dataset = client.post(
        f"/api/files/table/{METEO}",
        json={**WINTERS, "analyses": [], "datasets": ["pl.imgw.hydro_daily"]},
        headers=SAME_SITE,
    )
    station = client.post("/api/files/table/999999999", json=WINTERS, headers=SAME_SITE)

    assert problem(analysis, 404, "not_found")["details"]["option"] == "analyses"
    assert problem(dataset, 404, "not_found")["details"]["option"] == "datasets"
    problem(station, 404, "not_found")


def test_a_table_comes_only_from_the_page_as_json_within_its_limit(client):
    path = f"/api/files/table/{METEO}"

    other = client.post(
        path, json=WINTERS, headers={**SAME_SITE, "Sec-Fetch-Site": "cross-site"}
    )
    text = client.post(
        path,
        content=json.dumps(WINTERS),
        headers={**SAME_SITE, "Content-Type": "text/plain"},
    )
    large = client.post(path, content=b" " * (BODY_MAX_BYTES + 1), headers=SAME_SITE)
    read = client.get(path)

    problem(other, 403, "forbidden")
    assert problem(text, 400, "validation_error")["details"]["reason"] == (
        "content_type"
    )
    assert problem(large, 413, "validation_error")["details"]["reason"] == ("too_large")
    assert read.status_code == 405
    assert read.headers["allow"] == "POST"


# --- the bounds of the file -------------------------------------------------------------


def test_a_file_grown_past_its_bound_is_413_while_the_largest_body_of_plain_cells_is_not(
    client,
):
    path = f"/api/files/table/{HYDRO}"
    table = {
        "table": "wide",
        "datasets": ["pl.imgw.hydro_daily"],
        "columns": [f"c{i}" for i in range(100)],
    }
    grown = {**table, "rows": [[1e300] * 100] * 400}
    plain = {**table, "rows": [[1234.5678] * 100] * 1800}
    assert len(json.dumps(plain)) > 0.9 * BODY_MAX_BYTES

    refused = client.post(path, json=grown, headers=SAME_SITE)
    answer = client.post(path, json=plain, headers=SAME_SITE)

    details = problem(refused, 413, "validation_error")["details"]
    assert details == {"reason": "too_large", "maximum": FILE_MAX_BYTES}
    assert answer.status_code == 200, answer.text
    assert len(parsed(answer.content)) == 1801


def test_a_table_is_read_and_written_off_the_event_loop(client, monkeypatch):
    seen = []

    def outside(function):
        def called(*args):
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                seen.append(function.__name__)
            return function(*args)

        return called

    monkeypatch.setattr(_tables, "parse_table", outside(parse_table))
    monkeypatch.setattr(_tables, "table_csv", outside(table_csv))
    table = {**WINTERS, "analyses": [], "datasets": ["pl.imgw.hydro_daily"]}

    answer = client.post(f"/api/files/table/{HYDRO}", json=table, headers=SAME_SITE)

    assert answer.status_code == 200, answer.text
    assert seen == ["parse_table", "table_csv"]


def test_a_body_nested_too_deep_is_not_json():
    with pytest.raises(GuiError) as caught:
        parse_table(b"[" * 200_000)

    assert caught.value.details == {"reason": "json"}
