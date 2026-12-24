"""Offline scenarios for the cell-keyed PMAXTP store (recorded HTTP only)."""

import hashlib
import json
from pathlib import Path

import httpx
import pytest
import respx

from obserwator.attribution import attribution
from obserwator.commands import check_command, command_for_version
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.fetch import fetch_pmaxtp
from obserwator.store import current_version, init_store, iter_store
from obserwator.store.pmaxtp import check_pmaxtp, read_pmaxtp, sync_pmaxtp

FIXTURES = Path(__file__).parents[1] / "fixtures" / "store"
RECORDINGS = {
    item["case"]: item
    for item in json.loads((FIXTURES / "recordings.json").read_text(encoding="utf-8"))[
        "interactions"
    ]
}
FIRST = RECORDINGS["pmaxtp_pot_first"]
SAME_CELL = RECORDINGS["pmaxtp_pot_same_cell"]
AMP = RECORDINGS["pmaxtp_amp"]


def recorded(router, entry, payload=None):
    return router.get(entry["url"]).mock(
        return_value=httpx.Response(
            entry["status"], json=entry["json"] if payload is None else payload
        )
    )


def tree(root: Path):
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


@pytest.fixture
def store(tmp_path):
    return init_store(tmp_path / "store")


def test_cell_key_comes_from_api_response(store):
    notices = []
    with respx.mock as router:
        route = recorded(router, FIRST)
        result = sync_pmaxtp(
            store,
            method="POT",
            latitude=52.23,
            longitude=21.01,
            on_notice=notices.append,
        )
    assert route.call_count == 1
    assert (result.status, result.ind_x, result.ind_y) == ("new", 751, 317)
    relative = result.version.relative_to(store.root)
    assert relative.parts[:4] == ("pmaxtp", "versions", "POT", "751_317")
    raw = result.version.read_bytes()
    assert relative.parent.name.endswith("_" + hashlib.sha256(raw).hexdigest()[:8])
    cell = json.loads(raw)
    assert cell == {
        "schema": "obserwator-pmaxtp/1",
        "method": "POT",
        "edition": "1996-2025",
        "ind_x": 751,
        "ind_y": 317,
        "center": {"lon": 21.007098333333, "lat": 52.234416666667},
        "data": {
            "ks": {"15": {"50": 13.93}},
            "sg": {"15": {"50": 14.47}},
            "rb": {"15": {"50": 0.55}},
        },
        # PS, PP, M; N, RK (ADR-012 D4)
        **attribution("pmaxtp").fields(),
    }
    meta = json.loads(
        result.version.with_name("cell.json.meta.json").read_text(encoding="utf-8")
    )
    assert (
        meta["dataset"] == "pl.imgw.pmaxtp"
        and meta["sha256"] == hashlib.sha256(raw).hexdigest()
    )
    assert meta["request"]["ind_x"] == 751 and meta["request"]["latitude"] == 52.23
    assert meta["extra"]["derived"] == "pmaxtp"
    assert meta["extra"]["edition"] == result.result.edition == "1996-2025"
    assert meta["downloaded_at"].startswith(result.result.fetched_at[:-1])
    assert meta["extra"]["version"]["label_source"] == "downloaded"
    assert meta["license"] == {
        "id": "IMGW-PIB",
        "attribution": ". ".join(attribution("pmaxtp").attribution),
        "url": "https://klimat.imgw.pl/opady-maksymalne",
    }
    assert result.result.data.get_precipitation(15, 50) == 13.93
    assert result.result.latitude == 52.23
    assert any(n.code == "license_terms" for n in notices)


def test_second_point_in_same_cell_reuses_version_and_amp_is_separate(store):
    with respx.mock as router:
        recorded(router, FIRST)
        recorded(router, SAME_CELL)
        recorded(router, AMP)
        first = sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
        second = sync_pmaxtp(store, method="POT", latitude=52.2301, longitude=21.0101)
        amp = sync_pmaxtp(store, method="AMP", latitude=52.23, longitude=21.01)
    assert second.status == "unchanged" and second.version == first.version
    assert second.result.latitude == 52.2301
    assert len(list(first.version.parents[1].iterdir())) == 1
    assert amp.status == "new"
    assert amp.version.relative_to(store.root).parts[:4] == (
        "pmaxtp",
        "versions",
        "AMP",
        "751_317",
    )
    assert amp.result.data.get_precipitation(15, 50) == 12.05


def test_raw_response_is_stored_byte_identical_beside_cell(store):
    # Non-canonical JSON (indentation, extra spaces) proves the bytes are not re-encoded.
    raw = (
        json.dumps(FIRST["json"], indent=1, ensure_ascii=True)
        .replace('"point"', '"point" ')
        .encode()
    )
    with respx.mock as router:
        router.get(FIRST["url"]).mock(return_value=httpx.Response(200, content=raw))
        recorded(router, SAME_CELL)
        first = sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
        before = tree(store.root)
        again = sync_pmaxtp(store, method="POT", latitude=52.2301, longitude=21.0101)
    stored = first.version.with_name("response.json").read_bytes()
    assert stored == raw
    meta = json.loads(
        first.version.with_name("cell.json.meta.json").read_text(encoding="utf-8")
    )
    assert meta["extra"]["response"] == {
        "name": "response.json",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size_bytes": len(raw),
    }
    # The version identity stays the cell.json SHA; only cell + sidecar + response exist.
    assert meta["sha256"] == hashlib.sha256(first.version.read_bytes()).hexdigest()
    assert sorted(p.name for p in first.version.parent.iterdir()) == [
        "cell.json",
        "cell.json.meta.json",
        "response.json",
    ]
    assert (again.status, again.version) == ("unchanged", first.version)
    assert tree(store.root) == before
    entries = list(iter_store(store))
    assert [e.kind for e in entries] == ["pmaxtp"], entries
    with respx.mock:  # offline
        assert read_pmaxtp(store, method="POT", ind_x=751, ind_y=317) == read_pmaxtp(
            store, method="POT", ind_x=751, ind_y=317, version=first.version.parent
        )
    assert (
        read_pmaxtp(store, method="POT", ind_x=751, ind_y=317).data == first.result.data
    )


def test_mismatched_user_indices_and_empty_data_create_nothing(store):
    empty = {**FIRST["json"], "data": {}}
    no_index = {
        **FIRST["json"],
        "point": {k: v for k, v in FIRST["json"]["point"].items() if k != "indX"},
    }
    outside = RECORDINGS["pmaxtp_outside_grid"]
    with respx.mock as router:
        route = recorded(router, FIRST)
        recorded(router, outside)
        with pytest.raises(ObserwatorValidationError, match="751_317"):
            sync_pmaxtp(
                store,
                method="POT",
                latitude=52.23,
                longitude=21.01,
                ind_x=750,
                ind_y=317,
            )
        with pytest.raises(ObserwatorValidationError):
            sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01, ind_x=751)
        with pytest.raises(ObserwatorValidationError, match="outside the PMAXTP grid"):
            sync_pmaxtp(store, method="POT", latitude=54.9, longitude=23.9)
        for payload in (empty, no_index):
            route.mock(return_value=httpx.Response(200, json=payload))
            with pytest.raises(ObserwatorDataError):
                sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
        assert not (store.root / "pmaxtp").exists()
        route.mock(return_value=httpx.Response(200, json=FIRST["json"]))
        matched = sync_pmaxtp(
            store, method="POT", latitude=52.23, longitude=21.01, ind_x=751, ind_y=317
        )
    assert matched.status == "new"


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("Brak pliku, pradopodobnie poza obszarem PL", ObserwatorValidationError),
        ("Wewnętrzny błąd serwera", ObserwatorDataError),
    ],
)
def test_api_error_maps_outside_grid_to_validation_and_writes_nothing(
    store, error, expected
):
    payload = {
        "point": {**FIRST["json"]["point"], "indX": 696, "indY": 69},
        "data": {},
        "error": error,
    }
    before = tree(store.root)
    with respx.mock as router:
        recorded(router, FIRST, payload)
        with pytest.raises(expected, match=error):
            sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
    assert tree(store.root) == before


def test_check_pmaxtp_makes_no_request_and_writes_nothing(store):
    with respx.mock as router:  # unmocked requests raise
        before = tree(store.root)
        plan = check_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
        assert [a.status for a in plan.actions] == ["unverifiable"] and plan.items == ()
        plan = check_pmaxtp(
            store, method="POT", latitude=52.23, longitude=21.01, ind_x=751, ind_y=317
        )
        assert (
            plan.actions[0].status == "unverifiable"
            and "no local version" in plan.actions[0].detail
        )
        assert tree(store.root) == before
        route = recorded(router, FIRST)
        created = sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
        after = tree(store.root)
        plan = check_pmaxtp(
            store, method="POT", latitude=52.23, longitude=21.01, ind_x=751, ind_y=317
        )
        assert route.call_count == 1
    assert plan.actions[0].status == "unverifiable"
    assert created.version.relative_to(store.root).as_posix() in plan.actions[0].detail
    assert tree(store.root) == after
    with pytest.raises(ObserwatorValidationError):
        check_pmaxtp(store, method="XYZ", latitude=52.23, longitude=21.01)


def test_read_pmaxtp_offline_current_and_explicit_version(store):
    changed = {
        **FIRST["json"],
        "data": {
            "ks": {"15": {"50": 20.0}},
            "sg": {"15": {"50": 21.0}},
            "rb": {"15": {"50": 0.5}},
        },
    }
    with respx.mock as router:
        route = recorded(router, FIRST)
        old = sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
        route.mock(return_value=httpx.Response(200, json=changed))
        new = sync_pmaxtp(store, method="POT", latitude=52.23, longitude=21.01)
    assert new.status == "new" and new.version != old.version
    with respx.mock:  # offline: any HTTP request would fail
        current = read_pmaxtp(store.root, method="POT", ind_x=751, ind_y=317)
        previous = read_pmaxtp(
            store,
            method="POT",
            ind_x=751,
            ind_y=317,
            version=old.version.parent.relative_to(store.root),
        )
        assert current.data.get_precipitation(15, 50) == 20.0
        assert previous.data.get_precipitation(15, 50) == 13.93
        assert (current.latitude, current.longitude) == (
            52.234416666667,
            21.007098333333,
        )
        with pytest.raises(ObserwatorStoreError) as missing:
            read_pmaxtp(store, method="AMP", ind_x=751, ind_y=317)
        assert missing.value.code == "not_found"
        with pytest.raises(ObserwatorValidationError):
            read_pmaxtp(store, method="POT", ind_x=1, ind_y=2, version=old.version)
        absent = old.version.parents[1] / "2026-01-01_00000000"
        with pytest.raises(ObserwatorStoreError) as missing_version:
            read_pmaxtp(store, ind_x=751, ind_y=317, version=absent)
        assert missing_version.value.code == "not_found"


def test_method_defaults_to_pot_in_check_sync_and_read(store):
    with respx.mock as router:
        route = recorded(router, FIRST)
        plan = check_pmaxtp(store, latitude=52.23, longitude=21.01)
        synced = sync_pmaxtp(store, latitude=52.23, longitude=21.01)
    assert route.call_count == 1
    assert plan.actions[0].detail.startswith("POT ")
    assert synced.version.relative_to(store.root).parts[2] == "POT"
    with respx.mock:  # offline
        assert read_pmaxtp(store, ind_x=751, ind_y=317) == read_pmaxtp(
            store, method="POT", ind_x=751, ind_y=317
        )


def test_unknown_method_names_the_option(store):
    with pytest.raises(ObserwatorValidationError) as error:
        check_pmaxtp(store, latitude=52.23, longitude=21.01, method="XYZ")
    assert error.value.details == {"option": "method", "allowed": ["POT", "AMP"]}


# --------------------------------------------------------------------------
# The editions of the atlas
# --------------------------------------------------------------------------

ANSWER = json.loads(
    (FIXTURES.parent / "pmaxtp" / "answer_1996-2025_POT.json").read_text(
        encoding="utf-8"
    )
)
"""A whole answer of the atlas of 1996-2025, as IMGW-PIB gave it."""
KAMIENNIK = {"latitude": 51.0154, "longitude": 15.8898}
CELL = {"ind_x": 240, "ind_y": 439}
SLOT = "pmaxtp:pl.imgw.pmaxtp:POT/240_439"
FORMER_24H = 128.58
"""24 h, p = 1 % of the cell in the atlas of 1986-2015 [mm]."""


@pytest.fixture
def former(store):
    """A store with the cell as it was written before cells named their edition."""
    payload = json.loads(json.dumps(ANSWER["json"]))
    payload["data"]["ks"]["1440"]["1"] = FORMER_24H
    with respx.mock as router:
        router.get(ANSWER["url"]).mock(return_value=httpx.Response(200, json=payload))
        stored = sync_pmaxtp(store, **KAMIENNIK)
    cell = json.loads(stored.version.read_bytes())
    del cell["edition"]
    data = json.dumps(cell, ensure_ascii=False).encode()
    sidecar = stored.version.with_name("cell.json.meta.json")
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    del meta["extra"]["edition"]
    meta["sha256"], meta["size_bytes"] = hashlib.sha256(data).hexdigest(), len(data)
    # Downloaded later than any sync of the test: only its edition keeps it aside.
    meta["downloaded_at"] = "2099-01-01T00:00:00Z"
    stored.version.write_bytes(data)
    sidecar.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    directory = stored.version.parent
    renamed = directory.with_name(f"{directory.name[:-8]}{meta['sha256'][:8]}")
    directory.rename(renamed)
    return renamed / "cell.json"


def test_a_whole_answer_of_the_current_atlas(respx_mock):
    respx_mock.get(ANSWER["url"]).respond(json=ANSWER["json"])

    result = fetch_pmaxtp(**KAMIENNIK)

    assert result.edition == ANSWER["edition"] == "1996-2025"
    assert result.data.get_precipitation(1440, 1) == 145.00
    assert result.data.get_precipitation(5, 1) == 20.69
    tables = (result.data.ks, result.data.sg, result.data.rb)
    assert [(len(t), {len(row) for row in t.values()}) for t in tables] == [
        (16, {27})
    ] * 3


def test_a_cell_of_the_former_atlas_is_never_current(store, former):
    relative = former.relative_to(store.root)

    with pytest.raises(ObserwatorStoreError) as error:
        read_pmaxtp(store, **CELL)
    assert error.value.code == "not_found"
    assert error.value.details == {
        "reason": "other_edition",
        "edition": "1986-2015",
        "version": relative.as_posix(),
    }
    assert current_version(store, slot=SLOT) is None
    plan = check_pmaxtp(store, **KAMIENNIK, **CELL)
    assert "1986-2015" in plan.actions[0].detail
    planned = check_command("pmaxtp read", options={**CELL, "root": store.root})
    assert [action.status for action in planned.result.actions] == ["missing"]


def test_a_cell_of_the_former_atlas_stays_readable_with_its_edition(store, former):
    before = former.read_bytes()

    kept = read_pmaxtp(store, **CELL, version=former)

    assert (kept.edition, kept.fetched_at) == ("1986-2015", "2099-01-01T00:00:00Z")
    assert kept.data.get_precipitation(1440, 1) == FORMER_24H
    assert [entry.kind for entry in iter_store(store)] == ["pmaxtp"]

    with respx.mock as router:
        router.get(ANSWER["url"]).mock(
            return_value=httpx.Response(200, json=ANSWER["json"])
        )
        synced = sync_pmaxtp(store, **KAMIENNIK)
        again = sync_pmaxtp(store, **KAMIENNIK)

    assert (synced.status, again.status) == ("new", "unchanged")
    current = read_pmaxtp(store, **CELL)
    assert current.edition == "1996-2025"
    assert current.data.get_precipitation(1440, 1) == 145.00
    assert current_version(store, slot=SLOT).version == synced.version
    assert former.read_bytes() == before


def test_no_command_is_given_for_a_cell_of_the_former_atlas(store, former):
    with pytest.raises(ObserwatorError) as error:
        command_for_version(former.relative_to(store.root), root=store.root)

    assert error.value.code == "unsupported"
    assert error.value.details["reason"] == "command_not_rebuildable"
    assert error.value.details["edition"] == "1986-2015"


def test_a_plain_cell_names_its_edition_and_time(tmp_path):
    with respx.mock as router:
        recorded(router, FIRST)
        result = sync_pmaxtp(
            output_dir=tmp_path / "out", latitude=52.23, longitude=21.01
        )

    cell = json.loads(result.version.read_bytes())
    assert cell["edition"] == result.result.edition == "1996-2025"
    assert cell["fetched_at"] == result.result.fetched_at
