"""The `geoip_refresh` `/worker` task: downloads the newest GeoLite2 City database and overwrites the one stored copy
(`decisions/signin_location_geolite.md`; Cloud Scheduler, weekly).

The copy is one fixed object of the media bucket (`sign_in_place.GEOIP_DATABASE_KEY`). Overwriting it is how the old
copy is destroyed, as the GeoLite EULA asks within 30 days of a new release: the bucket keeps no object versions, and a
soft-deleted generation lasts 7 days. A failed download or upload writes nothing and keeps the stored copy; it answers
500 so the Scheduler job shows the failure (the job has no retries: MaxMind allows 30 downloads a day).
"""
from typing import Any, Awaitable, Callable, Tuple

from ..domain.sign_in_place import GEOIP_DATABASE_KEY
from ..ports.media_storage_port import MediaStoragePort
from ..utils.logger import logger

CONTENT_TYPE = "application/octet-stream"


class GeoDatabaseRefreshTask:
    """A `WorkerTask`: `download()` gives the database's bytes, `storage` keeps them under `key`."""

    def __init__(self, *, download: Callable[[], Awaitable[bytes]], storage: MediaStoragePort,
                 key: str = GEOIP_DATABASE_KEY) -> None:
        self._download = download
        self._storage = storage
        self._key = key

    async def __call__(self, payload: dict[str, Any], headers: dict[str, Any]) -> Tuple[dict[str, Any], int]:
        try:
            data = await self._download()
        except Exception as exc:
            logger.error(f"💥 [GeoIP] refresh: the download failed, the stored copy stays: {type(exc).__name__}: {exc}",
                         exc_info=True)
            return {"status": "download_failed"}, 500
        try:
            await self._storage.store(data, self._key, CONTENT_TYPE)
        except Exception as exc:
            logger.error(f"💥 [GeoIP] refresh: the upload failed, the stored copy stays: {type(exc).__name__}: {exc}",
                         exc_info=True)
            return {"status": "store_failed"}, 500
        logger.info(f"[GeoIP] refresh: stored {len(data)} bytes at {self._key}")
        return {"status": "ok", "bytes": len(data)}, 200
