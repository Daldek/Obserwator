"""pl.imgw.meteo_subdaily: the synoptic terms of IMGW-PIB as an hourly series (ADR-074).

The archives are real ones of danepubliczne.imgw.pl (2026-12) with the rows of a few
days: ``1991_1995_375_s.zip`` (Warszawa-Okęcie, eight terms on 1992-07-01, then every
hour), ``1966_1970_510_s.zip`` (Śnieżka, 1966-07-28 with the direction 630 at 13:00),
``2024_100_s.zip`` (Kołobrzeg, 2024-03-20 to 22, with three hours absent and hours without a
measurement) and ``2026_10_s.zip``, the monthly file of the whole country, with two
stations.
"""

import csv
import io
import json
import weakref
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest
import respx

from obserwator._parsing.meteo import synop_term_points
from obserwator.commands import run_command
from obserwator.datasets import _archive_from_path
from obserwator.exceptions import ObserwatorDataError
from obserwator.fetch import DownloadResult
from obserwator.store import (
    build_series,
    init_store,
    read_series,
    reader,
    write_archive,
)
from obserwator.store.export import export_series
from obserwator.store.sync import sync_store
from obserwator.urls import IMGW_PUBLIC_DATA_URL

FIXTURES = Path(__file__).parents[1] / "fixtures" / "synop"
TERMS = "pl.imgw.meteo_synop_terms"
SERIES = "pl.imgw.meteo_subdaily"
OKECIE, SNIEZKA, KOLOBRZEG = "352200375", "350150510", "354150100"
FOLDER = "dane_meteorologiczne/terminowe/synop"
S1991 = _archive_from_path(TERMS, f"{FOLDER}/1991_1995/1991_1995_375_s.zip")
S1966 = _archive_from_path(TERMS, f"{FOLDER}/1966_1970/1966_1970_510_s.zip")
S2024 = _archive_from_path(TERMS, f"{FOLDER}/2024/2024_100_s.zip")
M2026 = _archive_from_path(TERMS, f"{FOLDER}/2026/2026_10_s.zip")
SIGNAL = {"ETag": '"t1"', "Last-Modified": "Tue, 07 Jan 2025 13:38:00 GMT"}
# The offsets of the columns of s_t_format.txt.
KRWR, FWR, PORW, WO6G = 23, 25, 27, 48


def content(archive):
    return (FIXTURES / "archives" / archive.server_path).read_bytes()


def rows(archive):
    """The CSV rows of the one member of a recorded archive, as published."""
    with zipfile.ZipFile(io.BytesIO(content(archive))) as package:
        (name,) = package.namelist()
        text = package.read(name).decode("cp1250")
    return list(csv.reader(io.StringIO(text)))


def zipped(name, cells):
    text = io.StringIO()
    csv.writer(text, quoting=csv.QUOTE_ALL, lineterminator="\r\n").writerows(cells)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr(name, text.getvalue().encode("cp1250"))
    return buffer.getvalue()


def store(root, archive, data=None):
    data = content(archive) if data is None else data
    response = DownloadResult(
        data, archive.url, SIGNAL["ETag"], SIGNAL["Last-Modified"], len(data)
    )
    return write_archive(root, archive=archive, response=response)


def points(archive, number, data=None, month=None):
    """{(station, variable): {time: (value, flag)}} of an archive."""
    return {
        (station, variable): {time: (m.value, m.flag) for time, m in found}
        for station, variable, found in synop_term_points(
            archive.server_path,
            content(archive) if data is None else data,
            number=number,
            month=month,
        )
    }


def built(raw, data, first, last):
    report = build_series(data, raw_root=raw, dataset=SERIES, start=first, end=last)
    assert (report.status, report.problems) == ("new", ())
    (month,) = report.months
    return month.version


def table(version, station):
    path = version.parent / "stations" / f"{station}.parquet"
    return {row["time"]: row for row in pq.read_table(path).to_pylist()}


@pytest.fixture
def raw(tmp_path):
    return init_store(tmp_path / "raw").root


# --------------------------------------------------------------------------
# The terms as read
# --------------------------------------------------------------------------


def test_a_variable_wind_has_a_speed_and_no_direction():
    found = points(S1991, "375")
    published = {
        f"{r[2]}-{r[3]}-{r[4]}T{r[5]}:00:00+00:00": (r[KRWR], float(r[FWR]))
        for r in rows(S1991)
    }
    variable = {time for time, (code, _) in published.items() if code == "999"}

    assert len(variable) == 28
    for time, (code, speed) in published.items():
        direction = found[(OKECIE, "wind_direction")][time]
        assert found[(OKECIE, "wind_speed")][time] == (speed, "value")
        assert found[(OKECIE, "wind_variable")][time] == (
            float(time in variable),
            "value",
        )
        if time in variable:
            assert direction == (None, "missing") and speed > 0
        elif speed == 0:
            assert direction == (0.0, "no_phenomenon") and code == "0"
        else:
            assert direction == (float(code), "value")


def test_a_gust_nobody_noted_is_no_gust_of_0():
    gusts = points(S1991, "375")[(OKECIE, "wind_gust")]
    noted = {time: value for time, (value, flag) in gusts.items() if flag == "value"}

    # 1993: 0 without a status at 79 of 80 terms, whatever the speed of the wind.
    assert list(noted.values()) == [14.0] and len(gusts) == 80
    assert {flag for _, flag in gusts.values()} == {"value", "missing"}
    # 2024: status 9 says that there was none, status 8 that nothing was measured.
    found = points(S2024, "100")
    gusts, speeds = (found[(KOLOBRZEG, f"wind_{name}")] for name in ("gust", "speed"))
    assert gusts["2024-03-22T00:00:00+00:00"] == (0.0, "no_phenomenon")
    assert gusts["2024-03-21T05:00:00+00:00"] == (None, "missing")
    noted = {time: value for time, (value, flag) in gusts.items() if flag == "value"}
    assert noted and all(value > speeds[time][0] for time, value in noted.items())


def test_an_hour_without_a_measurement_has_no_value_and_no_direction():
    found = points(S2024, "100")

    for variable in ("wind_speed", "wind_direction", "wind_variable"):
        time = "2024-03-21T03:00:00+00:00"
        assert found[(KOLOBRZEG, variable)][time] == (None, "missing")


def test_only_the_month_asked_is_read():
    april = points(S1991, "375", month=(date(1993, 4, 1), date(1993, 4, 30)))
    july = points(S1991, "375", month=(date(1992, 7, 1), date(1992, 7, 31)))

    assert len(april[(OKECIE, "Tair")]) == 72 and len(july[(OKECIE, "Tair")]) == 8
    assert points(S1991, "375", month=(date(1994, 1, 1), date(1994, 1, 31))) == {}
    whole = points(S1991, "375")
    assert {**july[(OKECIE, "Tair")], **april[(OKECIE, "Tair")]} == whole[
        (OKECIE, "Tair")
    ]


def test_the_month_is_found_however_the_file_quotes_it():
    cells = [row for row in rows(S1991) if row[2] == "1993"]
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows(cells)
    plain = io.BytesIO()
    with zipfile.ZipFile(plain, "w") as package:
        package.writestr("s_t_375_1991_1995.csv", text.getvalue().encode("cp1250"))
    month = (date(1993, 4, 1), date(1993, 4, 30))

    assert points(S1991, "375", plain.getvalue(), month) == points(
        S1991, "375", month=month
    )


@pytest.mark.parametrize(
    ("change", "text"),
    [
        (lambda row: row[:100], "row 2"),
        (lambda row: ["352200376", *row[1:]], "375"),
        (lambda row: [*row[:5], "24", *row[6:]], "row 2"),
        (lambda row: [*row[:FWR], "x", *row[FWR + 1 :]], "row 2"),
    ],
)
def test_a_malformed_row_is_refused_with_its_number(change, text):
    first, second = rows(S1991)[:2]
    data = zipped("s_t_375_1991_1995.csv", [first, change(second)])

    with pytest.raises(ObserwatorDataError, match=text):
        points(S1991, "375", data)


def test_an_hour_given_twice_is_read_once_unless_its_values_differ():
    first = rows(S1991)[0]
    twice = zipped("s_t_375_1991_1995.csv", [first, first])
    other = zipped(
        "s_t_375_1991_1995.csv", [first, [*first[:FWR], "9", *first[FWR + 1 :]]]
    )

    assert len(points(S1991, "375", twice)[(OKECIE, "wind_speed")]) == 1
    with pytest.raises(ObserwatorDataError, match="row 2"):
        points(S1991, "375", other)


# --------------------------------------------------------------------------
# The series
# --------------------------------------------------------------------------


def test_the_series_of_a_month_equals_the_rows_of_the_file(raw, tmp_path):
    store(raw, S1991)

    version = built(raw, tmp_path / "data", date(1993, 4, 1), date(1993, 4, 30))

    found = table(version, OKECIE)
    april = [row for row in rows(S1991) if row[2] == "1993"]
    assert len(found) == len(april) == 72
    for row in april:
        hour = found[datetime(*(int(cell) for cell in row[2:6]), tzinfo=UTC)]
        assert hour["wind_speed_value"] == float(row[FWR])
        assert hour["wind_variable_value"] == float(row[KRWR] == "999")
        if row[KRWR] == "999":
            assert hour["wind_direction_value"] is None
        else:
            assert hour["wind_direction_value"] == float(row[KRWR])
    calm = found[datetime(1993, 4, 27, 21, tzinfo=UTC)]
    assert (calm["wind_speed_value"], calm["wind_speed_flag"]) == (0.0, "value")
    assert calm["wind_direction_flag"] == "no_phenomenon"
    index = json.loads(version.read_text(encoding="utf-8"))
    assert (index["month"], index["tiers"]) == ("1993-04", ["verified"])
    # The same archives give the month again unchanged.
    again = build_series(
        tmp_path / "data",
        raw_root=raw,
        dataset=SERIES,
        start=date(1993, 4, 1),
        end=date(1993, 4, 30),
    )
    assert again.status == "unchanged"


def test_the_hours_between_the_terms_are_no_gaps(raw, tmp_path):
    store(raw, S1991)
    store(raw, S2024)
    data = tmp_path / "data"

    july = built(raw, data, date(1992, 7, 1), date(1992, 7, 31))
    march = built(raw, data, date(2024, 3, 1), date(2024, 3, 31))

    # Eight terms a day in 1992, the rain of six hours at four of them.
    stations = json.loads(july.read_text(encoding="utf-8"))["stations"]
    variables = stations[OKECIE]["variables"]
    assert (variables["Tair"]["with_value"], variables["Tair"]["gaps"]) == (8, [])
    assert (variables["P_6h"]["with_value"], variables["P_6h"]["gaps"]) == (4, [])
    # The last hour of the 20th and three of the next five have no row, two of them no
    # measurement: one gap of a station that observes every hour.
    stations = json.loads(march.read_text(encoding="utf-8"))["stations"]
    speed = stations[KOLOBRZEG]["variables"]["wind_speed"]
    assert speed["with_value"] == 66
    assert speed["gaps"] == [["2024-03-20T23:00:00Z", "2024-03-21T04:00:00Z"]]


def test_a_direction_beyond_the_circle_is_an_error_of_the_provider(raw, tmp_path):
    store(raw, S1966)

    version = built(raw, tmp_path / "data", date(1966, 7, 1), date(1966, 7, 31))

    hour = table(version, SNIEZKA)[datetime(1966, 7, 28, 13, tzinfo=UTC)]
    assert hour["wind_direction_value"] is None
    assert hour["wind_direction_provider_error"] is True
    assert hour["wind_variable_value"] is None
    assert hour["wind_speed_value"] == 4.0


@pytest.mark.parametrize("number", ["100", "001"])
def test_a_station_file_replaces_its_rows_of_the_monthly_file(raw, tmp_path, number):
    # The year is over: Okęcie's own file joins the monthly files the raw root keeps.
    # Of the station numbers one sorts before the month's name and one after it.
    code = f"352200{number}"
    country = [[code, *row[1:]] if row[0] == KOLOBRZEG else row for row in rows(M2026)]
    own = [
        [*row[:FWR], str(int(row[FWR]) + 1), *row[FWR + 1 :]]
        for row in country
        if row[0] == code
    ]
    store(raw, M2026, zipped("s_t_10_2026.csv", country))
    yearly = _archive_from_path(TERMS, f"{FOLDER}/2026/2026_{number}_s.zip")
    store(raw, yearly, zipped(f"s_t_{number}_2026.csv", own))

    version = built(raw, tmp_path / "data", date(2026, 10, 1), date(2026, 10, 31))

    speeds = [row["wind_speed_value"] for row in table(version, code).values()]
    assert speeds == [float(row[FWR]) for row in own]
    other = [row["wind_speed_value"] for row in table(version, OKECIE).values()]
    assert other == [float(row[FWR]) for row in country if row[0] == OKECIE]


def test_the_terms_are_synchronized_and_exported(raw, tmp_path):
    with respx.mock(assert_all_called=False) as server:
        base = f"{IMGW_PUBLIC_DATA_URL}/{FOLDER}"
        for name in ("1991_1995", "2026"):
            listing = FIXTURES / "listings" / f"terms_{name}.html"
            server.get(f"{base}/{name}/").mock(
                return_value=httpx.Response(200, text=listing.read_text())
            )
        server.head(url__startswith=f"{base}/").mock(
            return_value=httpx.Response(200, headers=SIGNAL)
        )
        for archive in (S1991, M2026):
            server.get(archive.url).mock(
                return_value=httpx.Response(
                    200, headers=SIGNAL, content=content(archive)
                )
            )
        report = sync_store(
            raw,
            datasets=[TERMS],
            years=[1993, 2026],
            months=[10],
            stations=[OKECIE],
        )
    assert [(item.slot, item.status) for item in report.items] == [
        (f"archive:{TERMS}:1991_1995/1991_1995_375_s.zip", "new"),
        (f"archive:{TERMS}:2026/2026_10_s.zip", "new"),
    ]
    data = tmp_path / "data"
    built(raw, data, date(1993, 4, 1), date(1993, 4, 30))
    target = tmp_path / "wind.csv"

    export_series(
        root=data, dataset=SERIES, station=OKECIE, format="csv", output=target
    )

    lines = [
        line
        for line in target.read_text(encoding="utf-8").splitlines()
        if not line.startswith("#")
    ]
    header, first = lines[0].split(","), lines[1].split(",")
    row = dict(zip(header, first, strict=True))
    assert row["time"].startswith("1993-04-05T00:00")
    assert header[1:].count("wind_direction [deg]") == 1
    assert row["wind_variable [0/1]"] in {"0.0", "1.0", "0", "1"}
    records = list(read_series(root=data, dataset=SERIES, station=OKECIE))
    assert len(records) == 72


def test_the_hours_of_a_station_are_not_held_all_at_once(raw, tmp_path, monkeypatch):
    # Sixty years of nine variables took 1.4 GB as records, for a page of ten too.
    store(raw, S1991)
    data = tmp_path / "data"
    built(raw, data, date(1992, 7, 1), date(1992, 7, 31))
    alive, most, made = weakref.WeakValueDictionary(), [0], [0]
    records = reader._records

    def counted(*args, **options):
        for record in records(*args, **options):
            made[0] += 1
            alive[made[0]] = record
            most[0] = max(most[0], len(alive))
            yield record

    monkeypatch.setattr(reader, "_records", counted)
    given = {"root": data, "dataset": SERIES, "station": OKECIE}

    lines = sum(1 for _ in export_series(**given))
    page = run_command("series read", options={**given, "limit": 1})

    assert lines == page.page.total + 1
    assert made[0] == page.page.total + 1 >= 25
    assert most[0] <= 3


@pytest.mark.parametrize(
    ("start", "end"),
    [(None, None), (date(1992, 7, 2), None), (None, date(2026, 10, 1))],
)
def test_a_page_reads_the_files_of_its_own_months(
    raw, tmp_path, monkeypatch, start, end
):
    for archive in (S1991, M2026):
        store(raw, archive)
    data = tmp_path / "data"
    built(raw, data, date(1992, 7, 1), date(1992, 7, 31))
    built(raw, data, date(2026, 10, 1), date(2026, 10, 31))
    given = {"root": data, "dataset": SERIES, "station": OKECIE}
    given |= {k: v for k, v in (("start", start), ("end", end)) if v is not None}
    whole = tuple(read_series(**given))
    files, records = [], reader._version_records
    monkeypatch.setattr(
        reader,
        "_version_records",
        lambda path, *args, **options: (
            files.append(path.parent.parent.name) or records(path, *args, **options)
        ),
    )

    pages, cursor = [], {}
    while cursor is not None:
        page = run_command("series read", options={**given, "limit": 7, **cursor})
        assert page.page.total == len(whole) > 14
        pages.append((page.result, files[:]))
        files.clear()
        following = page.page.next_cursor
        cursor = None if following is None else {"cursor": following}

    assert sum((found for found, _ in pages), ()) == whole
    cut = {"1992-07"} if start else {"2026-10"} if end else set()
    for found, read in pages:
        own = {f"{record.date:%Y-%m}" for record in found}
        assert set(read) == own | cut
        assert len(read) == len(set(read))
