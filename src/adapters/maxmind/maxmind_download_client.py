"""MaxMindDownloadClient — fetches the newest GeoLite2 City database from MaxMind (`decisions/signin_location_geolite.md`).

One GET of the database's permalink with HTTP basic auth (account id : license key). MaxMind answers with a redirect to
its file storage, followed without the credentials (httpx drops `Authorization` on a redirect to another origin). The
tar.gz holds `GeoLite2-City_<date>/GeoLite2-City.mmdb` next to its licence texts; that one member is returned as bytes,
after `maxminddb` has opened it and its metadata names a GeoLite2 City database, so a broken or wrong download never
replaces a good stored copy. An archive or member past its cap is refused before it is read whole.

MaxMind allows 30 downloads a day per account; the weekly `geoip_refresh` uses one. The licence key and the account id
are never logged and never part of an error's text (the URL carries neither).
"""
import asyncio
import io
import tarfile
from typing import Callable

import httpx

from .city_database import open_city_database

DOWNLOAD_URL = "https://download.maxmind.com/geoip/databases/GeoLite2-City/download?suffix=tar.gz"
DATABASE_SUFFIX = ".mmdb"
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024      # the archive is ~30 MB (2026-12)
MAX_DATABASE_BYTES = 300 * 1024 * 1024     # the database is ~50 MB (2026-12)
TIMEOUT_S = 120.0


def extract_city_database(archive: bytes) -> bytes:
    """The one `.mmdb` member of the tar.gz `archive`, checked to open as a GeoLite2 City database. ValueError when the
    archive holds none, more than one, or one past `MAX_DATABASE_BYTES`, or when it is not that database."""
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        members = [m for m in tar.getmembers() if m.isfile() and m.name.endswith(DATABASE_SUFFIX)]
        if len(members) != 1:
            raise ValueError(f"expected one {DATABASE_SUFFIX} file in the archive, found {len(members)}")
        member = members[0]
        if member.size > MAX_DATABASE_BYTES:
            raise ValueError(f"the database is {member.size} bytes, over the {MAX_DATABASE_BYTES} cap")
        handle = tar.extractfile(member)
        if handle is None:
            raise ValueError("the database member cannot be read")
        data = handle.read()
    open_city_database(data).close()
    return data


class MaxMindDownloadClient:
    """Downloads the GeoLite2 City database with the account's credentials."""

    def __init__(self, account_id: str, license_key: str, *,
                 transport: Callable[[], httpx.AsyncBaseTransport] = httpx.AsyncHTTPTransport) -> None:
        """`transport` makes the HTTP transport of one download (the network; tests pass a mock one)."""
        self._auth = httpx.BasicAuth(account_id, license_key)
        self._transport = transport

    async def city_database(self) -> bytes:
        """The newest database as bytes. Raises on an HTTP error, a cap passed, or a file that is not the database."""
        async with httpx.AsyncClient(transport=self._transport(), timeout=TIMEOUT_S, follow_redirects=True) as client:
            async with client.stream("GET", DOWNLOAD_URL, auth=self._auth) as response:
                response.raise_for_status()
                declared = int(response.headers.get("content-length") or 0)
                if declared > MAX_ARCHIVE_BYTES:
                    raise ValueError(f"the archive is {declared} bytes, over the {MAX_ARCHIVE_BYTES} cap")
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_ARCHIVE_BYTES:
                        raise ValueError(f"the archive passed the {MAX_ARCHIVE_BYTES} byte cap")
                    chunks.append(chunk)
        return await asyncio.get_running_loop().run_in_executor(None, extract_city_database, b"".join(chunks))
