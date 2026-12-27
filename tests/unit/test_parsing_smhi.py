"""
The parsers of SMHI's observation APIs (`obserwator._parsing.smhi`, ADR-048).

The fixtures in ``tests/fixtures/smhi`` are cut from the intake's recorded answers of
2026-12-08 (``docs/providers/smhi.md``): a metobs
station list cut to five stations, archives cut after their first rows (their headers
and SMHI's explanations right of the values kept), whole small archives of closed
stations, and the latest months cut to their first values.
"""

import gzip
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from obserwator._parsing import smhi
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_smhi_stations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "smhi"


def fixture(name):
    """The bytes of a fixture."""
    return (FIXTURES / name).read_bytes()


def parameter_list(api, key, stations):
    """A parameter's station list of ``api`` holding ``stations`` (dicts of fields)."""
    host = smhi.HOSTS[api]
    return json.dumps(
        {
            "key": str(key),
            "title": f"Parameter {key}",
            "summary": "",
            "unit": "celsius",
            "link": [
                {
                    "href": f"https://{host}/api/version/1.0/parameter/{key}.json",
                    "rel": "parameter",
                    "type": "application/json",
                }
            ],
            "station": [
                {
                    "name": f"Station {item.get('id')}",
                    "key": str(item.get("id")),
                    **item,
                }
                for item in stations
            ],
        }
    ).encode()


def moment(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


class TestCodes:
    def test_code_names_the_api(self):
        assert smhi.station_code("metobs", 98230) == "SMHI-M98230"
        assert smhi.station_code("hydroobs", 98230) == "SMHI-H98230"

    @pytest.mark.parametrize(
        ("code", "parsed"),
        [
            ("SMHI-M98230", ("metobs", 98230)),
            ("SMHI-H3", ("hydroobs", 3)),
            ("SMHI-M0", None),
            ("SMHI-X1", None),
            ("SMHI-M123456789", None),
            ("CMEMS-M1", None),
            ("98230", None),
        ],
    )
    def test_station_number(self, code, parsed):
        assert smhi.station_number(code) == parsed


class TestStore:
    def test_packed_is_deterministic_and_read_back(self):
        data = fixture("metobs-p1-98230-corrected.csv")
        assert smhi.packed(data) == smhi.packed(data)
        assert smhi.plain(smhi.packed(data)) == data
        # An answer as it came is read as it is.
        assert smhi.plain(data) == data

    def test_broken_gzip(self):
        with pytest.raises(ObserwatorDataError):
            smhi.plain(smhi.packed(b"x" * 100)[:-8])


class TestStationLists:
    def test_metobs_list(self):
        parameter = smhi.read_parameter(fixture("metobs-p1.json"), filename="1.json")
        assert (parameter.api, parameter.key, parameter.unit) == (
            "metobs",
            "1",
            "celsius",
        )
        stations = {station.number: station for station in parameter.stations}
        assert sorted(stations) == [18, 98230, 106690, 154860, 188850]
        observatory = stations[98230]
        assert observatory.active
        assert observatory.name == "Stockholm-Observatoriekullen A"
        assert (observatory.latitude, observatory.longitude) == (59.3417, 18.0549)
        assert observatory.height == 43.133
        assert (observatory.owner, observatory.owner_category) == ("SMHI", "CLIMATE")
        assert observatory.start == moment("1996-10-01T00:00:00")
        closed = stations[154860]
        assert not closed.active
        assert closed.end == moment("1996-08-31T23:59:59")

    def test_stored_list_reads_the_same(self):
        data = fixture("metobs-p1.json")
        assert smhi.read_parameter(
            smhi.packed(data), filename="1.json.gz"
        ) == smhi.read_parameter(data, filename="1.json")

    def test_public_parser_gives_codes_of_the_api(self):
        stations = parse_smhi_stations(fixture("metobs-p1.json"), filename="1.json")
        assert {station.station_code for station in stations} == {
            "SMHI-M18",
            "SMHI-M98230",
            "SMHI-M106690",
            "SMHI-M154860",
            "SMHI-M188850",
        }
        assert {(station.kind, station.provider) for station in stations} == {
            ("meteo", "SMHI")
        }

    def test_hydroobs_list_is_hydro(self):
        data = parameter_list("hydroobs", 1, [{"id": 2357, "active": True}])
        (station,) = parse_smhi_stations(data, filename="1.json")
        assert (station.station_code, station.kind) == ("SMHI-H2357", "hydro")

    def test_hydroobs_list_with_its_catchments(self):
        parameter = smhi.read_parameter(fixture("hydroobs-p1.json"), filename="1.json")
        assert (parameter.api, parameter.key, parameter.unit) == (
            "hydroobs",
            "1",
            "m³/s",
        )
        stations = {station.number: station for station in parameter.stations}
        assert sorted(stations) == [3, 4, 18, 1537, 1890, 2357, 90050]
        abisko = stations[2357]
        assert (abisko.name, abisko.active, abisko.owner, abisko.height) == (
            "ABISKO",
            True,
            "SMHI",
            None,
        )
        assert (
            abisko.region,
            abisko.catchment_name,
            abisko.catchment_number,
            abisko.catchment_size,
        ) == (1, "TORNEÄLVEN", 1000, 3345.5)
        assert stations[1537].owner == "Extern/SMHI"

    def test_hydroobs_placeholders_are_unknown(self):
        listed = smhi.read_parameter(fixture("hydroobs-p1.json"), filename="1.json")
        stations = {station.number: station for station in listed.stations}
        # -9999 of an area or a region, and an area of 0 km², are no facts.
        assert stations[3].catchment_size is None
        assert (stations[90050].region, stations[90050].catchment_size) == (None, None)
        data = parameter_list(
            "hydroobs",
            4,
            [
                {
                    "id": 80057,
                    "active": False,
                    "owner": "-",
                    "catchmentName": "--",
                    "catchmentNumber": -9999,
                }
            ],
        )
        (station,) = smhi.read_parameter(data, filename="4.json").stations
        assert (station.owner, station.catchment_name, station.catchment_number) == (
            None,
            None,
            None,
        )

    @pytest.mark.parametrize(
        "content",
        [
            b"<html>404</html>",
            b"[]",
            json.dumps({"key": "1"}).encode(),
            parameter_list("metobs", 1, [{"id": 1}]),
            parameter_list("metobs", 1, [{"active": True, "key": "x"}]),
            json.dumps({"key": "1", "station": [], "link": []}).encode(),
        ],
        ids=["html", "array", "no-station", "no-active", "no-id", "no-api"],
    )
    def test_refused(self, content):
        with pytest.raises(ObserwatorDataError):
            smhi.read_parameter(content, filename="1.json")


class TestPeriods:
    def test_metobs_period_updated(self):
        assert (
            smhi.read_period(fixture("metobs-p1-98230-period.json"), filename="p")
            == "2026-09-01T06:00:00Z"
        )

    def test_hydroobs_names_it_on_its_data_file_only(self):
        assert (
            smhi.read_period(fixture("hydroobs-p1-2357-period.json"), filename="p")
            == "2026-12-07T11:59:59Z"
        )

    def test_period_without_updated(self):
        assert smhi.read_period(b'{"data": [{"key": null}]}', filename="p") is None

    @pytest.mark.parametrize("content", [b"<html/>", b'{"key": "x"}', b"[]"])
    def test_no_period(self, content):
        with pytest.raises(ObserwatorDataError):
            smhi.read_period(content, filename="p")


class TestArchives:
    def test_hourly_archive(self):
        data = fixture("metobs-p1-98230-corrected.csv")
        head = smhi.read_head(data, filename="data.csv")
        assert head == smhi.Head(
            api="metobs",
            station=98230,
            name="Stockholm-Observatoriekullen A",
            parameter="Lufttemperatur",
            summary="momentanvärde, 1 gång/tim",
            unit="celsius",
            layout="instant",
            updated="2026-09-01T06:00:00Z",
        )
        values = list(smhi.read_values(data, filename="data.csv"))
        assert len(values) == 30
        assert values[0] == smhi.Value(moment("1996-10-01T00:00:00"), 10.2, "G")
        # An hour without a value has no row (02:00 of 1 October).
        assert [value.time.hour for value in values[:3]] == [0, 1, 3]
        assert values[-1] == smhi.Value(moment("1996-10-02T08:00:00"), 7.4, "Y")

    def test_daily_sum_of_its_interval_and_day(self):
        data = fixture("metobs-p5-98230-corrected.csv")
        head = smhi.read_head(data, filename="data.csv")
        assert (head.layout, head.unit) == ("interval", "millimeter")
        first = next(smhi.read_values(data, filename="data.csv"))
        assert first == smhi.Value(
            moment("1996-10-01T06:00:01"),
            0.1,
            "G",
            day=date(1996, 10, 1),
            end=moment("1996-10-02T06:00:00"),
        )

    def test_daily_mean_keeps_smhi_day(self):
        values = list(
            smhi.read_values(fixture("metobs-p2-12722-corrected.csv"), filename="d")
        )
        # 00:00:01 of 31 December to 00:00 of 1 January is SMHI's 31 December.
        assert (values[0].day, values[0].end) == (
            date(2012, 12, 31),
            moment("2013-01-01T00:00:00"),
        )
        assert {value.quality for value in values} == {"Y"}

    def test_snow_depth_at_its_instant_in_metres(self):
        data = fixture("metobs-p8-53740-corrected.csv")
        assert smhi.read_head(data, filename="d").unit == "meter"
        assert list(smhi.read_values(data, filename="d")) == [
            smhi.Value(moment("1963-02-04T06:00:00"), 0.1, "G")
        ]
        assert smhi.FACTORS["metobs", "8"] == 100.0

    @pytest.mark.parametrize(
        ("name", "updated"),
        [
            ("metobs-p19-72500-corrected.csv", "1922-09-30T23:59:59Z"),
            ("metobs-p7-98160-corrected.csv", "1996-02-29T23:59:59Z"),
        ],
    )
    def test_archive_without_values(self, name, updated):
        data = fixture(name)
        assert smhi.read_head(data, filename=name).updated == updated
        assert list(smhi.read_values(data, filename=name)) == []

    def test_stored_archive_reads_the_same(self):
        data = fixture("metobs-p5-98230-corrected.csv")
        stored = smhi.packed(data)
        assert smhi.read_head(stored, filename="d") == smhi.read_head(
            data, filename="d"
        )
        assert list(smhi.read_values(stored, filename="d")) == list(
            smhi.read_values(data, filename="d")
        )

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            (b";10.2;G;;", b";warm;G;;"),
            (b";10.2;G;;", b";10.2;g;;"),
            (b"1996-10-01;00:00:00", b"1996-13-01;00:00:00"),
            (b"Datum;Tid (UTC)", b"Dag;Tid (UTC)"),
            (b"Parameternamn", b"Parameter"),
            (b"Stationsnummer", b"Nummer"),
        ],
        ids=["value", "quality", "time", "header", "parameter", "station"],
    )
    def test_refused(self, old, new):
        data = fixture("metobs-p1-98230-corrected.csv").replace(old, new, 1)
        with pytest.raises(ObserwatorDataError):
            list(smhi.read_values(data, filename="data.csv"))

    def test_not_utf8(self):
        with pytest.raises(ObserwatorDataError):
            smhi.read_head(b"Stationsnamn;Stationsnummer\n\xff\xfe;1\n", filename="d")

    def test_hydro_daily_archive_of_smhis_day(self):
        data = fixture("hydroobs-p1-2357-corrected.csv")
        head = smhi.read_head(data, filename="data.csv")
        assert head == smhi.Head(
            api="hydroobs",
            station=2357,
            name="ABISKO",
            parameter="Vattenföring (Dygn)",
            summary=None,
            unit="m³/s",
            layout="day",
            # Of a daily archive SMHI gives the day of its end.
            updated="2026-12-07",
        )
        values = list(smhi.read_values(data, filename="data.csv"))
        assert len(values) == 22
        # SMHI's day is UTC+2's all year: 22:00 UTC of the day before to 22:00 UTC.
        assert values[0] == smhi.Value(
            moment("1984-08-16T22:00:00"),
            107.0,
            "G",
            day=date(1984, 8, 17),
            end=moment("1984-08-17T22:00:00"),
        )
        # The last days, which SMHI has not controlled yet.
        assert [(value.day, value.value, value.quality) for value in values[-2:]] == [
            (date(2026, 12, 6), 44.7, "O"),
            (date(2026, 12, 7), 44.4, "O"),
        ]

    @pytest.mark.parametrize(
        ("name", "parameter", "unit", "first", "updated"),
        [
            (
                "hydroobs-p3-1906-corrected.csv",
                "Vattenstånd",
                "cm",
                (date(1967, 1, 1), 16168.0, "G"),
                "2026-12-07",
            ),
            (
                "hydroobs-p4-80057-corrected.csv",
                "Vattendragstemperatur",
                "°C",
                (date(1975, 1, 3), 0.3, "O"),
                "1975-12-29",
            ),
        ],
        ids=["level", "temperature"],
    )
    def test_hydro_daily_level_and_temperature(
        self, name, parameter, unit, first, updated
    ):
        data = fixture(name)
        head = smhi.read_head(data, filename=name)
        assert (head.parameter, head.unit, head.layout, head.updated) == (
            parameter,
            unit,
            "day",
            updated,
        )
        value = next(smhi.read_values(data, filename=name))
        assert (value.day, value.value, value.quality) == first

    def test_quarter_hours_at_the_start_of_their_step(self):
        data = fixture("hydroobs-p2-2357-corrected.csv")
        head = smhi.read_head(data, filename="data.csv")
        assert (head.parameter, head.layout, head.updated) == (
            "Vattenföring (15 min)",
            "instant",
            "2026-12-07T11:59:59Z",
        )
        values = list(smhi.read_values(data, filename="data.csv"))
        assert values[:2] == [
            smhi.Value(moment("1984-08-16T09:15:00"), 111.0, "G"),
            smhi.Value(moment("1984-08-16T09:30:00"), 111.0, "G"),
        ]
        assert len(values) == 19


class TestLatestMonths:
    def test_hourly_values(self):
        data = fixture("metobs-p1-98230-latest-months.json")
        head = smhi.read_head(data, filename="data.json")
        assert (head.api, head.station, head.layout) == ("metobs", 98230, "instant")
        assert head.updated == "2026-12-08T00:00:00Z"
        values = list(smhi.read_values(data, filename="data.json"))
        assert len(values) == 30
        assert values[0] == smhi.Value(moment("2026-07-31T01:00:00"), 20.2, "G")

    def test_daily_values_with_their_day(self):
        data = fixture("metobs-p5-98230-latest-months.json")
        assert smhi.read_head(data, filename="d").layout == "interval"
        first = next(smhi.read_values(data, filename="d"))
        assert first == smhi.Value(
            moment("2026-07-30T06:00:01"),
            0.9,
            "G",
            day=date(2026, 7, 30),
            end=moment("2026-07-31T06:00:00"),
        )

    def test_value_without_number_is_left_out(self):
        document = json.loads(fixture("metobs-p1-98230-latest-months.json"))
        document["value"][0]["value"] = None
        data = json.dumps(document).encode()
        values = list(smhi.read_values(data, filename="d"))
        assert len(values) == 29

    def test_stored_json_reads_the_same(self):
        data = fixture("metobs-p1-98230-latest-months.json")
        assert list(smhi.read_values(gzip.compress(data), filename="d")) == list(
            smhi.read_values(data, filename="d")
        )

    def test_refused(self):
        document = json.loads(fixture("metobs-p1-98230-latest-months.json"))
        document["value"][3]["quality"] = 7
        with pytest.raises(ObserwatorDataError):
            list(smhi.read_values(json.dumps(document).encode(), filename="d"))


@pytest.mark.parametrize(
    "text", ["2026-11-01", "2026-11-01 ", "2026-11-01T06:00+01:00"]
)
def test_a_date_alone_or_a_time_of_a_zone_is_no_time_of_smhi(text):
    with pytest.raises(ObserwatorDataError):
        smhi._moment(text, "file.csv", "row 1")
