"""
Unit tests for the archive downloads of obserwator.fetch (respx-mocked HTTP).

Live reads are covered by test_fetch_live.py, ``download_archives`` by
test_download_archives.py.
"""

import io
import zipfile

import httpx
import pytest

from obserwator import (
    __version__,
    archive_files,
    download_archives,
    fetch_hydro_current,
    fetch_hydro_current_async,
    fetch_hydro_states,
)
from obserwator._client import BEFORE_RETRY, Client
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorValidationError,
)
from obserwator.fetch import (
    DownloadResult,
    _spool,
    download_hydro_data,
    download_hydro_data_async,
    download_meteo_data,
    download_meteo_data_async,
)
from obserwator.store import init_store, sync_store

ARCHIVE = "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne"
HYDRO = f"{ARCHIVE}/dane_hydrologiczne"
METEO = f"{ARCHIVE}/dane_meteorologiczne"
HYDRO_DAILY = f"{HYDRO}/dobowe/2020/codz_2020_03.zip"
METEO_MONTHLY = f"{METEO}/miesieczne/klimat/2023/2023_m_k.zip"


def _zip_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("dane.csv", "149190310,SAN ESCOBAR\n")
    return buffer.getvalue()


# Golden URLs recorded from build_hydro_url/build_meteo_url before the registry cutover.
GOLDEN = [
    ("hydro", ("dobowe", 2023, 13), f"{HYDRO}/dobowe/2023/zjaw_2023.zip"),
    ("hydro", ("dobowe", 2022, 3), f"{HYDRO}/dobowe/2022/codz_2022_03.zip"),
    ("hydro", ("dobowe", 2024), f"{HYDRO}/dobowe/2024/codz_2024.zip"),
    ("hydro", ("miesieczne", 2024), f"{HYDRO}/miesieczne/2024/mies_2024.zip"),
    (
        "hydro",
        ("polroczne_i_roczne", 2020, None, "Q"),
        f"{HYDRO}/polroczne_i_roczne/2020/polr_Q_2020.zip",
    ),
    (
        "meteo",
        ("miesieczne", "synop", 1995),
        f"{METEO}/miesieczne/synop/1991_1995/1991_1995_m_s.zip",
    ),
    ("meteo", ("miesieczne", "klimat", 2023), METEO_MONTHLY),
    (
        "meteo",
        ("terminowe", "klimat", 2001, 1),
        f"{METEO}/terminowe/klimat/2001/2001_01_k.zip",
    ),
    ("meteo", ("dobowe", "opad", 1995), f"{METEO}/dobowe/opad/1991_1995/1995_o.zip"),
]


def _download(family, arguments):
    return (download_hydro_data if family == "hydro" else download_meteo_data)(
        *arguments
    )


def _download_async(family, arguments):
    function = (
        download_hydro_data_async if family == "hydro" else download_meteo_data_async
    )
    return function(*arguments)


@pytest.mark.parametrize("family, arguments, url", GOLDEN)
async def test_legacy_arguments_hit_the_same_urls_sync_and_async(
    respx_mock, family, arguments, url
):
    payload = _zip_bytes()
    headers = {"ETag": '"e"', "Last-Modified": "Sat, 17 Oct 2026 12:00:00 GMT"}
    route = respx_mock.get(url).respond(content=payload, headers=headers)
    expected = DownloadResult(
        payload, url, '"e"', headers["Last-Modified"], len(payload)
    )
    assert _download(family, arguments) == expected
    assert await _download_async(family, arguments) == expected
    assert route.call_count == 2


def test_missing_headers_remain_none(respx_mock):
    respx_mock.get(HYDRO_DAILY).mock(
        return_value=httpx.Response(200, stream=httpx.ByteStream(_zip_bytes()))
    )
    result = download_hydro_data("dobowe", 2020, 3)
    assert (result.etag, result.last_modified, result.content_length) == (
        None,
        None,
        None,
    )


def test_redirect_is_followed_and_final_url_reported(respx_mock):
    final = "https://mirror.example/codz_2020_03.zip"
    respx_mock.get(HYDRO_DAILY).respond(302, headers={"Location": final})
    respx_mock.get(final).respond(content=_zip_bytes())
    assert download_hydro_data("dobowe", 2020, 3).url == final


@pytest.mark.parametrize(
    "function, arguments, option",
    [
        (download_hydro_data, ("dobowe", 2020), "month"),
        (download_hydro_data, ("polroczne_i_roczne", 2020), "param"),
        (download_meteo_data, ("dobowe", "klimat", 2001), "month"),
        (download_meteo_data, ("terminowe", "klimat", 2004), "month"),
        (download_hydro_data, ("dobowe", "2020", 3), "year"),
    ],
)
def test_ambiguous_legacy_arguments_are_validation_errors(
    respx_mock, function, arguments, option
):
    with pytest.raises(ObserwatorValidationError) as error:
        function(*arguments)
    assert error.value.code == "validation_error"
    assert error.value.details["option"] == option
    assert not respx_mock.calls


@pytest.mark.parametrize(
    "arguments, reason",
    [(("terminowe", "opad", 2023, 1), "not_published")],
)
async def test_unpublished_meteo_combinations_fail_before_request(
    respx_mock, arguments, reason
):
    with pytest.raises(ObserwatorValidationError) as error:
        download_meteo_data(*arguments)
    assert error.value.details["reason"] == reason
    with pytest.raises(ObserwatorValidationError):
        await download_meteo_data_async(*arguments)
    assert not respx_mock.calls


def test_unknown_interval_lists_registry_keys(respx_mock):
    with pytest.raises(ObserwatorValidationError) as error:
        download_hydro_data("roczne", 2020)
    assert "pl.imgw.hydro_daily" in error.value.details["allowed"]


@pytest.mark.parametrize(
    "mock, reason, status",
    [
        ({"side_effect": httpx.ReadTimeout}, "timeout", None),
        ({"side_effect": httpx.ConnectError}, "network", None),
        ({"return_value": httpx.Response(404)}, "http_status", 404),
    ],
    ids=["timeout", "network", "http_status"],
)
async def test_download_failure_is_source_unavailable(respx_mock, mock, reason, status):
    respx_mock.get(METEO_MONTHLY).mock(**mock)
    with pytest.raises(ObserwatorConnectionError) as sync_error:
        download_meteo_data("miesieczne", "klimat", 2023)
    with pytest.raises(ObserwatorConnectionError) as async_error:
        await download_meteo_data_async("miesieczne", "klimat", 2023)
    for error in (sync_error.value, async_error.value):
        assert error.code == "source_unavailable"
        assert error.details["url"] == METEO_MONTHLY
        assert error.details["reason"] == reason
        assert error.details.get("status") == status


@pytest.mark.parametrize(
    "response, message",
    [
        (httpx.Response(200, content=b"<html>"), "Invalid ZIP archive"),
        (
            httpx.Response(
                200,
                stream=httpx.ByteStream(_zip_bytes()),
                headers={"Content-Length": "duzo"},
            ),
            "Invalid Content-Length header",
        ),
    ],
)
def test_corrupt_download_is_data_error(respx_mock, response, message):
    respx_mock.get(HYDRO_DAILY).mock(return_value=response)
    with pytest.raises(ObserwatorDataError, match=message) as error:
        download_hydro_data("dobowe", 2020, 3)
    assert error.value.code == "data_error"


# --------------------------------------------------------------------------
# One way to ask a provider (Nogat DAT-9.3, DEV-13.2; ADR-071)
# --------------------------------------------------------------------------

NAME = f"obserwator/{__version__} (+https://github.com/Daldek/Obserwator)"
API = "https://danepubliczne.imgw.pl/api/data/hydro"
STATE = [{"id_stacji": "149180010", "stacja": "A"}]


def _archive_file():
    (file,) = archive_files("pl.imgw.hydro_monthly", years=2024)
    return file


def _listing_of(respx_mock):
    """What a sync asks before the file: its directory and its size."""
    respx_mock.head(url__regex=r"https://.*").mock(return_value=httpx.Response(200))
    respx_mock.get(url__regex=r"https://.*/$").mock(
        return_value=httpx.Response(200, text='<a href="mies_2024.zip">')
    )


def _plain(tmp_path):
    return download_archives(
        "pl.imgw.hydro_monthly", years=2024, output_dir=tmp_path / "out"
    ).items[0]


def _stored(tmp_path):
    root = init_store(tmp_path / "raw").root
    return sync_store(root, datasets=["pl.imgw.hydro_monthly"], years=2024).items[0]


# Each kind of request: what asks it, the answer of a success and what says it did.
KINDS = {
    "interactive": (
        lambda tmp_path: fetch_hydro_current(),
        lambda: httpx.Response(200, json=STATE),
        lambda found: [item.station_code for item in found] == ["149180010"],
    ),
    "archive in memory": (
        lambda tmp_path: download_hydro_data("miesieczne", 2024),
        lambda: httpx.Response(200, content=_zip_bytes()),
        lambda found: found.data[:2] == b"PK",
    ),
    "plain file": (
        _plain,
        lambda: httpx.Response(200, content=_zip_bytes()),
        lambda found: found.status == "downloaded",
    ),
    "store sync": (
        _stored,
        lambda: httpx.Response(200, content=_zip_bytes()),
        lambda found: found.status == "new",
    ),
    "station map": (
        lambda tmp_path: fetch_hydro_states(),
        lambda: httpx.Response(200, json=[]),
        lambda found: found == [],
    ),
}


@pytest.mark.parametrize("kind", list(KINDS))
def test_every_kind_of_request_names_the_program_and_is_sent_again(
    respx_mock, pauses, tmp_path, kind
):
    ask, success, right = KINDS[kind]
    _listing_of(respx_mock)
    route = respx_mock.get(url__regex=r"https://.*").mock(
        side_effect=[httpx.ConnectError("lost"), httpx.Response(503), success()]
        + [success() for _ in range(3)]
    )

    assert right(ask(tmp_path))
    assert pauses == [2.0, 4.0]
    assert {call.request.headers["User-Agent"] for call in route.calls} == {NAME}


@pytest.mark.parametrize(
    ("answer", "attempts", "waited"),
    [
        (httpx.Response(503), 3, [2.0, 4.0]),
        (httpx.Response(408), 3, [2.0, 4.0]),
        (httpx.Response(429, headers={"Retry-After": "30"}), 3, [30.0, 30.0]),
        (httpx.Response(429, headers={"Retry-After": "3600"}), 1, []),
        (httpx.Response(404), 1, []),
        (httpx.Response(403), 1, []),
        (httpx.TooManyRedirects("loop"), 1, []),
        (httpx.ConnectTimeout("lost"), 3, [2.0, 4.0]),
    ],
)
async def test_a_request_is_given_up_as_nogat_says_sync_and_async(
    respx_mock, pauses, answer, attempts, waited
):
    route = respx_mock.get(API).mock(
        side_effect=answer if isinstance(answer, Exception) else [answer] * attempts
    )

    with pytest.raises(ObserwatorConnectionError):
        fetch_hydro_current()
    assert (route.call_count, pauses) == (attempts, waited)

    pauses.clear()
    route.reset()
    route.side_effect = answer if isinstance(answer, Exception) else [answer] * attempts
    with pytest.raises(ObserwatorConnectionError):
        await fetch_hydro_current_async()
    assert (route.call_count, pauses) == (attempts, waited)


class _Broken(httpx.SyncByteStream):
    """A body lost after its first bytes."""

    def __iter__(self):
        yield b"PK"
        raise httpx.ReadError("lost")


@pytest.mark.parametrize("ask", [_plain, _stored])
def test_a_file_lost_on_the_way_is_asked_again_whole(respx_mock, pauses, tmp_path, ask):
    content = _zip_bytes()
    _listing_of(respx_mock)
    respx_mock.get(url__regex=r"https://.*").mock(
        side_effect=[
            httpx.Response(200, stream=_Broken()),
            httpx.Response(200, content=content),
        ]
    )

    assert ask(tmp_path).error is None
    assert pauses == [2.0]
    (saved,) = tmp_path.rglob("*.zip")
    assert saved.read_bytes() == content


def test_a_spooled_file_starts_from_nothing_after_a_loss(respx_mock, pauses, tmp_path):
    content = _zip_bytes()
    respx_mock.get(url__regex=r"https://.*").mock(
        side_effect=[
            httpx.Response(200, stream=_Broken()),
            httpx.Response(200, content=content),
        ]
    )
    target = tmp_path / "file"

    with Client() as client:
        found = _spool(client, _archive_file(), target, source="IMGW", cancel=None)

    assert (found.file, target.read_bytes(), pauses) == (target, content, [2.0])


def test_a_post_and_a_paced_run_are_not_repeated_by_the_client(respx_mock, pauses):
    route = respx_mock.route(url=API).mock(return_value=httpx.Response(503))

    with Client() as client:
        client.post(API, data={"f": "json"})
    with Client(retries=False) as client:
        client.get(API)

    assert (route.call_count, pauses) == (2, [])


def test_a_providers_floor_holds_before_a_retry_too(respx_mock, pauses):
    order = []
    respx_mock.get(API).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=[])]
    )

    with Client() as client:
        client.get(API, extensions={BEFORE_RETRY: lambda: order.append(len(pauses))})

    assert order == [1]  # after the pause, once
