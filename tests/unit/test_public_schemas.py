"""The public JSON Schemas of ``schemas/``: variables, current values, exports' codes.

``obserwator-variables/1`` and ``obserwator-current/1`` hold the documents the library
writes (ADR-043), ``obserwator-hec/1`` and ``obserwator-pmaxtp-result/1`` too, each with
an example; the station code of both export schemas is opaque, its grammar the
provider's ``station_code_pattern`` (ADR-003 D1, ADR-043), so the codes of every
provider, Gdańskie Wody's ``GDANSKIEWODY-<no>`` among them, validate. The catalog of a
provider whose border is not packaged marks its stations ``border_check`` (ADR-048 D9).
"""

import json
import re
from dataclasses import fields
from datetime import UTC, date, datetime

import jsonschema
import pytest

from obserwator import export_hec, export_series, export_stations
from obserwator._jsonable import jsonable
from obserwator._parsing.gdanskiewody import encode_month
from obserwator.current import CurrentReading, CurrentRow
from obserwator.datasets import _archive_from_path, get_dataset
from obserwator.fetch import DownloadResult
from obserwator.models import PMaXTPData, PMaXTPResult
from obserwator.providers.pl.gdanskiewody import ADAPTER
from obserwator.store import build_catalog, build_series, init_store, write_archive
from obserwator.store.hec import HecExport
from obserwator.store.writer import _canonical
from obserwator.testing import _interactions
from obserwator.variables import list_variables
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import SCHEMAS, schema_errors
from tests.unit.test_hec import DAILY, HOURLY, RABA, hec_roots

EXPORTS = ("obserwator-series-export-1", "obserwator-stations-export-1")
# The station code of both export schemas before ADR-043: IMGW-PIB, WIGOS, PIG-PIB.
OLD_CODE = "^([0-9]{9}|0-[0-9]{1,5}-[0-9]{1,5}-[0-9A-Z]{1,16}|[1-9][0-9]{0,5})$"
# A code of each grammar of today: IMGW-PIB, ČHMÚ's WIGOS ids, PIG-PIB, a provider
# file's network, Gdańskie Wody.
CODES = (
    "149190310",
    "0-203-1-900002",
    "0-203-0-90000000002",
    "0-203-1-VP0624",
    "6495",
    "1",
    "SIEC-01",
    "GDANSKIEWODY-1",
)
GDANSK = "GDANSKIEWODY-1"
GAUGE_NAMES = (
    ("station", "station_code"),
    ("gauge_zero_datum", "gauge_zero_vertical_crs"),
)
METEO_DAILY = "pl.gdanskiewody.meteo_daily"
RAIN_DAYS = (date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 3))

SEPTEMBER = {"start": date(2024, 9, 7), "end": date(2024, 9, 10)}


def code_patterns():
    """The station code pattern of each export schema: {schema name: pattern}."""
    found = {}
    for name in EXPORTS:
        schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text("utf-8"))
        if "station_code" in schema.get("$defs", {}):
            found[name] = schema["$defs"]["station_code"]["pattern"]
        else:
            found[name] = schema["properties"]["station"]["pattern"]
    return found


def reading(*rows):
    return jsonable(
        CurrentReading(
            provider="IMGW",
            kind="meteo",
            rows=rows,
            attribution=("Źródło danych: IMGW-PIB",),
            terms_notice=(),
        )
    )


def row(**changed):
    values = {
        "provider": "IMGW",
        "station": "250180590",
        "variable": "Tair",
        "value": -1.5,
        "unit": "degC",
        "time": datetime(2026, 12, 6, 10, tzinfo=UTC),
        "flag": "value",
        "tier": "operational",
    }
    return CurrentRow(**(values | changed))


# --------------------------------------------------------------------------
# obserwator-variables/1 and obserwator-current/1
# --------------------------------------------------------------------------


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_the_variables_document_follows_its_schema_in_both_languages(lang):
    document = jsonable(list_variables(), lang=lang)

    assert schema_errors(document, "obserwator-variables-1") == []


def test_a_variable_without_a_kind_or_with_a_bad_dataset_key_breaks_the_schema():
    document = jsonable(list_variables())
    first = document["variables"][0]
    no_kind = {**document, "variables": [{**first, "kinds": []}]}
    provider, codes = next(iter(first["providers"].items()))
    bad_key = [{**codes[0], "datasets": ["IMGW hydro daily"]}]
    bad_dataset = {
        **document,
        "variables": [{**first, "providers": {provider: bad_key}}],
    }

    assert schema_errors(no_kind, "obserwator-variables-1")
    assert schema_errors(bad_dataset, "obserwator-variables-1")


@pytest.mark.parametrize(
    "names, accepted",
    [
        (("station",), True),
        (("station_code",), True),
        (("station", "station_code"), True),
        ((), False),
    ],
)
@pytest.mark.parametrize(
    "name", ["obserwator-current-1", "obserwator-profile-1", *EXPORTS[:1]]
)
def test_a_station_goes_by_either_name_and_never_by_none(name, names, accepted):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text("utf-8"))
    if name == "obserwator-current-1":
        schema = {**schema["$defs"]["row"], "$defs": schema["$defs"]}
    assert schema["properties"]["station"]["deprecated"] is True
    only = {key: schema[key] for key in ("anyOf", "$defs") if key in schema}
    only["properties"] = {
        key: schema["properties"][key] for key in ("station", "station_code")
    }
    document = dict.fromkeys(names, GDANSK)

    assert jsonschema.Draft202012Validator(only).is_valid(document) is accepted
    assert not {"station", "station_code"} & set(schema["required"])


def test_a_reading_with_and_without_a_period_follows_its_schema():
    document = reading(
        row(variable="P", value=0.2, unit="mm", period="PT10M"),
        row(),
        row(provider="GDANSKIEWODY", station=GDANSK, variable="P", period="PT1H"),
    )

    assert "period" not in document["rows"][1]
    assert schema_errors(document, "obserwator-current-1") == []


@pytest.mark.parametrize(
    "changed",
    [
        {"flag": "estimated"},
        {"tier": "live"},
        {"period": "10 minutes"},
        {"station": "-1"},
        {"time": "2026-12-06T11:00:00+01:00"},
    ],
)
def test_a_row_out_of_the_schema_is_refused(changed):
    document = reading(row())
    document["rows"][0].update(changed)

    assert schema_errors(document, "obserwator-current-1")


# --------------------------------------------------------------------------
# The opaque station code of the export schemas (ADR-043)
# --------------------------------------------------------------------------


def test_every_grammar_of_today_matches_the_code_pattern_and_the_old_one_refused_gdansk():
    patterns = code_patterns()

    assert set(patterns.values()) == {"^[0-9A-Za-z][0-9A-Za-z._-]{0,63}$"}
    for pattern in patterns.values():
        assert [code for code in CODES if not re.fullmatch(pattern, code)] == []
        assert not re.fullmatch(pattern, "-1")
        assert not re.fullmatch(pattern, "A" * 65)
    assert re.fullmatch(OLD_CODE, GDANSK) is None
    assert re.fullmatch(OLD_CODE, "SIEC-01") is None


@pytest.mark.parametrize("roots", ["fixture_roots", "groundwater_pl_roots"])
def test_every_code_of_the_fixture_roots_matches_both_export_schemas(roots, request):
    root = request.getfixturevalue(roots).data.root
    codes = set()
    for path in root.glob("stations/versions/*/*/stations.geojson"):
        features = json.loads(path.read_text("utf-8"))["features"]
        codes |= {feature["properties"]["station_code"] for feature in features}
    for path in root.glob("series/versions/**/series.json"):
        codes |= set(json.loads(path.read_text("utf-8"))["stations"])

    assert codes
    for pattern in code_patterns().values():
        assert sorted(code for code in codes if not re.fullmatch(pattern, code)) == []


def gdansk_data(tmp_path, monkeypatch, **declared):
    """
    A data root of Gdańskie Wody: the recorded station list, station 1's rain of
    2026-11-01..03, the meteorological daily series and the provider's catalog, built
    with the adapter's attributes ``declared`` (``border``, ``border_unchecked``).
    """
    for name, value in declared.items():
        monkeypatch.setattr(ADAPTER, name, value)
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    cases = _interactions(["gdanskiewody_recordings.json"])
    raw = init_store(tmp_path / "raw").root
    listing = ADAPTER.station_file(
        get_dataset("pl.gdanskiewody.station_list"), "stations"
    )
    assert listing is not None
    month = _archive_from_path(
        "pl.gdanskiewody.measurements", "rest/measurements/1/rain/2026-11.json"
    )
    rain = {day: cases[f"m_1_rain_{day:%Y%m%d}"]["json"] for day in RAIN_DAYS}
    for archive, content in (
        (listing, _canonical(cases["stations"]["json"])),
        (month, encode_month(rain)),
    ):
        response = DownloadResult(content, archive.url, None, None, len(content))
        write_archive(raw, archive=archive, response=response)
    data = tmp_path / "data"
    build_series(data, raw_root=raw, dataset=METEO_DAILY)
    build_catalog(data, raw_root=raw, provider="GDANSKIEWODY")
    return data


@pytest.fixture
def gdansk_root(tmp_path, monkeypatch):
    """A data root of Gdańskie Wody as the provider declares itself (`gdansk_data`)."""
    return gdansk_data(tmp_path, monkeypatch)


def catalog_of(data):
    """The one catalog of a data root, as written."""
    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    return json.loads(path.read_text("utf-8"))


def test_the_exports_of_a_gdanskie_wody_station_follow_both_schemas(gdansk_root):
    stations = json.loads("".join(export_stations(gdansk_root)))
    series = json.loads(
        "".join(
            export_series(
                root=gdansk_root, dataset=METEO_DAILY, station=GDANSK, format="json"
            )
        )
    )

    assert GDANSK in {feature["id"] for feature in stations["features"]}
    assert schema_errors(stations, "obserwator-stations-export-1") == []
    assert (series["provider"], series["station"]) == ("GDANSKIEWODY", GDANSK)
    assert schema_errors(series, "obserwator-series-export-1") == []


# --------------------------------------------------------------------------
# border_check of a provider whose border is not packaged (ADR-048 D9)
# --------------------------------------------------------------------------


def test_a_provider_without_its_packaged_border_marks_every_station_unchecked(
    tmp_path, monkeypatch
):
    data = gdansk_data(tmp_path, monkeypatch, border=None, border_unchecked=True)
    catalog = catalog_of(data)
    stations = json.loads("".join(export_stations(data)))

    for document in (catalog, stations):
        assert len(document["features"]) > 1
        assert {
            feature["properties"].get("border_check")
            for feature in document["features"]
        } == {"unchecked"}
    assert contract_errors(catalog, "stations.geojson") == []
    assert schema_errors(stations, "obserwator-stations-export-1") == []


@pytest.mark.parametrize(
    "declared",
    [
        # A provider of no country (Copernicus Marine): nothing to say of a border.
        {"border": None},
        # A packaged border is checked whatever else the adapter says.
        {"border_unchecked": True},
        {},
    ],
    ids=["no-country", "border-wins", "default"],
)
def test_a_catalog_checked_or_of_no_country_carries_no_border_check(
    declared, tmp_path, monkeypatch
):
    data = gdansk_data(tmp_path, monkeypatch, **declared)
    stations = json.loads("".join(export_stations(data)))

    for document in (catalog_of(data), stations):
        assert document["features"]
        assert not any(
            "border_check" in feature["properties"] for feature in document["features"]
        )


def test_a_border_check_other_than_unchecked_breaks_both_schemas(tmp_path, monkeypatch):
    data = gdansk_data(tmp_path, monkeypatch, border=None, border_unchecked=True)
    catalog = catalog_of(data)
    stations = json.loads("".join(export_stations(data)))
    catalog["features"][0]["properties"]["border_check"] = "checked"
    stations["features"][0]["properties"]["border_check"] = "checked"

    assert contract_errors(catalog, "stations.geojson")
    assert schema_errors(stations, "obserwator-stations-export-1")


# --------------------------------------------------------------------------
# obserwator-hec/1 and obserwator-pmaxtp-result/1
# --------------------------------------------------------------------------


def example(name):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text("utf-8"))
    (found,) = schema["examples"]
    return found


@pytest.fixture(scope="module")
def hec_root(tmp_path_factory, fixture_roots):
    data, _ = hec_roots(
        tmp_path_factory.mktemp("hec-schema"),
        fixture_roots.raw.root,
        fixture_roots.data.root,
    )
    return data


@pytest.mark.parametrize(
    "options",
    [
        {"variables": ["H", "Q"], "program": "ras"} | SEPTEMBER,
        {"variables": ["Q"], "program": "hms"} | SEPTEMBER,
        {"dataset": HOURLY, "variables": ["Q"], "program": "hms", "tz": "UTC+01:00"},
        {"variables": ["Q"], "program": "ras", "form": "dss", "output": "hec.zip"}
        | SEPTEMBER,
    ],
    ids=["ras", "hms", "hourly", "dss"],
)
def test_what_series_hec_gives_follows_the_schema(hec_root, tmp_path, options):
    if "output" in options:
        pytest.importorskip("hecdss")
        options = {**options, "output": tmp_path / options["output"]}
    options = {"dataset": DAILY, "station": RABA} | options
    document = jsonable(export_hec(root=hec_root, **options))

    assert schema_errors(document, "obserwator-hec-1") == []


@pytest.mark.parametrize("source", ["live", "kept", "store", None])
def test_a_pmaxtp_result_follows_the_schema(source, pmaxtp_api_response):
    known = {"edition": "1996-2025", "fetched_at": "2026-12-01T08:15:00Z"}
    result = PMaXTPResult(
        method="AMP",
        latitude=52.23,
        longitude=21.01,
        data=PMaXTPData.from_api_response(pmaxtp_api_response),
        source=source,
        **(known if source else {}),
    )

    assert schema_errors(jsonable(result), "obserwator-pmaxtp-result-1") == []


@pytest.mark.parametrize(
    "name, model",
    [
        ("obserwator-hec-1", {field.name for field in fields(HecExport)}),
        ("obserwator-pmaxtp-result-1", set(PMaXTPResult.model_fields)),
    ],
)
def test_the_example_is_valid_and_has_every_field_of_the_document(name, model):
    assert schema_errors(example(name), name) == []
    assert model | {"schema"} <= set(example(name))


@pytest.mark.parametrize("old, new", GAUGE_NAMES)
def test_a_hec_document_has_either_name_of_a_renamed_field(old, new):
    document = example("obserwator-hec-1")
    without_old, without_new, without = (
        {key: value for key, value in document.items() if key not in names}
        for names in ((old,), (new,), (old, new))
    )

    assert schema_errors(without_old, "obserwator-hec-1") == []
    assert schema_errors(without_new, "obserwator-hec-1") == []
    assert schema_errors(without, "obserwator-hec-1")


@pytest.mark.parametrize(
    "name, changed",
    [
        ("obserwator-hec-1", {"form": "dss"}),
        ("obserwator-hec-1", {"table": None}),
        ("obserwator-hec-1", {"start_date": "2024-09-07"}),
        ("obserwator-hec-1", {"stage": "depth"}),
        ("obserwator-pmaxtp-result-1", {"method": "KS"}),
        ("obserwator-pmaxtp-result-1", {"fetched_at": "2026-12-01T09:15:00+01:00"}),
        (
            "obserwator-pmaxtp-result-1",
            {"data": {"ks": {"15": {"50.0": 5.1}}, "sg": {}, "rb": {}}},
        ),
    ],
)
def test_a_document_out_of_its_schema_is_refused(name, changed):
    assert schema_errors({**example(name), **changed}, name)
