"""The `geoip_refresh` task: the downloaded database overwrites the one stored copy; a failed download or upload writes
nothing new, keeps the stored copy, is logged and answers 500."""
import logging

from src.domain.sign_in_place import GEOIP_DATABASE_KEY
from src.services.geo_database_refresh_task import GeoDatabaseRefreshTask
from tests.support.task_file_fakes import InMemoryMediaStorage


def downloading(data: bytes):
    async def download() -> bytes:
        return data
    return download


async def failing_download() -> bytes:
    raise ConnectionError("download.maxmind.com did not answer")


async def test_the_new_database_overwrites_the_stored_copy():
    storage = InMemoryMediaStorage()
    storage.objects[GEOIP_DATABASE_KEY] = (b"last week's database", "application/octet-stream")

    body, status = await GeoDatabaseRefreshTask(download=downloading(b"this week's database"), storage=storage)({}, {})

    assert (status, body) == (200, {"status": "ok", "bytes": len(b"this week's database")})
    assert storage.objects == {GEOIP_DATABASE_KEY: (b"this week's database", "application/octet-stream")}


async def test_a_failed_download_writes_nothing_and_is_logged(caplog):
    storage = InMemoryMediaStorage()
    storage.objects[GEOIP_DATABASE_KEY] = (b"last week's database", "application/octet-stream")

    with caplog.at_level(logging.ERROR):
        body, status = await GeoDatabaseRefreshTask(download=failing_download, storage=storage)({}, {})

    assert (status, body) == (500, {"status": "download_failed"})
    assert storage.objects == {GEOIP_DATABASE_KEY: (b"last week's database", "application/octet-stream")}
    assert "the download failed" in caplog.text


async def test_a_failed_upload_is_logged_and_answers_500(caplog):
    class Refusing(InMemoryMediaStorage):
        async def store(self, data, key, content_type):
            raise RuntimeError("the bucket refused the write")

    storage = Refusing()
    with caplog.at_level(logging.ERROR):
        body, status = await GeoDatabaseRefreshTask(download=downloading(b"db"), storage=storage)({}, {})

    assert (status, body) == (500, {"status": "store_failed"})
    assert storage.objects == {}
    assert "the upload failed" in caplog.text
