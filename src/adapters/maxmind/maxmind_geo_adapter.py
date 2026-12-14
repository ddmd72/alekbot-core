"""MaxMindGeoAdapter — `GeoLocatorPort` over a local GeoLite2 City database (`decisions/signin_location_geolite.md`).

The database is one object in the media bucket (`sign_in_place.GEOIP_DATABASE_KEY`), overwritten weekly by the
`geoip_refresh` task. This adapter reads it through `MediaStoragePort` on first use into one in-process `maxminddb`
reader (memory mode: the reader keeps the ~50 MB file as the one bytes buffer it was given, no copy) and reads it again
once the copy it holds is `RELOAD_AFTER` old, so an instance never serves a copy more than a day older than the stored
one. A load runs as its own task, shielded from the caller's timeout, so a sign-in that stops waiting does not throw
the work away; concurrent callers share one load (the lock and the re-check inside it). A failed load keeps the reader
it had (none at first: every address is then unknown) and is tried again after `RETRY_AFTER`.

`locate` never raises and never logs the address: an exception's text can carry it, so only the exception's type is
logged. A non-public address (private, loopback, the shared "unknown" bucket name) is not looked up.
"""
import asyncio
import ipaddress
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional, Protocol, Set

from ...domain.sign_in_place import GEOIP_DATABASE_KEY, SignInPlace, place_from_record
from ...ports.geo_locator_port import GeoLocatorPort
from ...ports.media_storage_port import MediaStoragePort
from ...utils.logger import logger
from .city_database import open_city_database

class _Lookup(Protocol):
    def get(self, ip_address: str) -> Any: ...


class _NoDatabase:
    """The reader while no database is loaded: every address is unknown."""

    def get(self, ip_address: str) -> Any:
        return None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MaxMindGeoAdapter(GeoLocatorPort):
    """City and country of a public address, from the stored GeoLite2 City database."""

    RELOAD_AFTER = timedelta(days=1)
    RETRY_AFTER = timedelta(minutes=10)

    def __init__(self, storage: MediaStoragePort, key: str = GEOIP_DATABASE_KEY, *,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._storage = storage
        self._key = key
        self._clock = clock
        self._reader: _Lookup = _NoDatabase()
        self._next_load_at = datetime.min.replace(tzinfo=timezone.utc)    # the first use loads
        self._lock = asyncio.Lock()                                          # one load at a time
        self._loads: Set["asyncio.Future[None]"] = set()                    # loads in flight, held until done

    async def locate(self, address: str, language: str) -> Optional[SignInPlace]:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return None
        if not ip.is_global:
            return None
        try:
            if self._clock() >= self._next_load_at:
                load = asyncio.ensure_future(self._load())
                self._loads.add(load)
                load.add_done_callback(self._loads.discard)
                await asyncio.shield(load)
            return place_from_record(self._reader.get(str(ip)), language)
        except Exception as exc:
            logger.warning(f"[GeoIP] lookup failed, no place: {type(exc).__name__}")
            return None

    async def _load(self) -> None:
        """Read the stored database into a new reader, unless another load did since the caller looked."""
        async with self._lock:
            now = self._clock()
            if now < self._next_load_at:
                return
            try:
                data = await self._storage.fetch(self._key)
                reader = await asyncio.get_running_loop().run_in_executor(None, open_city_database, data)
            except FileNotFoundError:
                logger.warning("[GeoIP] no database is stored yet (the geoip_refresh task writes it); no sign-in place")
                self._next_load_at = now + self.RETRY_AFTER
                return
            except Exception as exc:
                logger.error(f"💥 [GeoIP] database not loaded, the previous reader stays: {type(exc).__name__}: {exc}",
                             exc_info=True)
                self._next_load_at = now + self.RETRY_AFTER
                return
            self._reader = reader
            self._next_load_at = now + self.RELOAD_AFTER
            built = datetime.fromtimestamp(reader.metadata().build_epoch, timezone.utc).date()
            logger.info(f"[GeoIP] database loaded: {len(data)} bytes, built {built.isoformat()}")
