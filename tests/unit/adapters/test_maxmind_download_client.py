"""MaxMindDownloadClient at its HTTP boundary (an httpx mock transport): one GET of the permalink with basic auth, the
redirect to the file storage followed without the credentials, and the one `.mmdb` member of the tar.gz returned after
it opened as a GeoLite2 City database. An HTTP error, an archive without the database, or a database of another kind
raises, so the refresh keeps the stored copy."""
import base64
import io
import tarfile

import httpx
import pytest

from src.adapters.maxmind.maxmind_download_client import DOWNLOAD_URL, MaxMindDownloadClient, extract_city_database
from tests.support.geoip_test_db import city_database_bytes

STORAGE_URL = "https://files.example.test/geolite2-city.tar.gz?signature=x"
ACCOUNT, KEY = "100001", "test-licence-key"


def archive(members) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


class MaxMind:
    """The permalink answers a redirect when the basic auth is right; the storage answers the archive."""

    def __init__(self, body: bytes, *, status: int = 200) -> None:
        self.body, self.status = body, status
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url) == DOWNLOAD_URL:
            expected = "Basic " + base64.b64encode(f"{ACCOUNT}:{KEY}".encode()).decode()
            if request.headers.get("authorization") != expected:
                return httpx.Response(401)
            return httpx.Response(302, headers={"location": STORAGE_URL})
        if str(request.url) == STORAGE_URL:
            return httpx.Response(self.status, content=self.body)
        return httpx.Response(404)


def client(server: MaxMind, key: str = KEY) -> MaxMindDownloadClient:
    return MaxMindDownloadClient(ACCOUNT, key, transport=lambda: httpx.MockTransport(server))


async def test_the_database_member_is_returned_and_the_redirect_carries_no_credentials(tmp_path):
    database = city_database_bytes(tmp_path)
    server = MaxMind(archive({"GeoLite2-City_20261211/COPYRIGHT.txt": b"c", "GeoLite2-City_20261211/LICENSE.txt": b"l",
                              "GeoLite2-City_20261211/GeoLite2-City.mmdb": database}))

    assert await client(server).city_database() == database
    assert [str(r.url) for r in server.requests] == [DOWNLOAD_URL, STORAGE_URL]
    assert "authorization" not in server.requests[1].headers


async def test_wrong_credentials_raise():
    with pytest.raises(httpx.HTTPStatusError):
        await client(MaxMind(b""), key="wrong").city_database()


async def test_a_storage_error_raises():
    with pytest.raises(httpx.HTTPStatusError):
        await client(MaxMind(b"", status=503)).city_database()


@pytest.mark.parametrize("members", [
    {"GeoLite2-City_20261211/LICENSE.txt": b"l"},
    {"a/GeoLite2-City.mmdb": b"x", "b/GeoLite2-City.mmdb": b"y"},
    {"GeoLite2-City_20261211/GeoLite2-City.mmdb": b"not a database"},
])
def test_an_archive_without_exactly_one_readable_database_is_refused(members):
    with pytest.raises(Exception):
        extract_city_database(archive(members))


def test_a_database_of_another_kind_is_refused(tmp_path):
    other = city_database_bytes(tmp_path, database_type="GeoLite2-ASN")
    with pytest.raises(ValueError, match="GeoLite2-City"):
        extract_city_database(archive({"GeoLite2-ASN_20261211/GeoLite2-City.mmdb": other}))
