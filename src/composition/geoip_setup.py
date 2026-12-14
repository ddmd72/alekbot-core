"""Composition helper: the sign-in place of a device session (`decisions/signin_location_geolite.md`).

`build_geoip` gives the two halves over the media bucket's one database object (`sign_in_place.GEOIP_DATABASE_KEY`):
the locator `DeviceSessionService` asks at every sign-in (`MaxMindGeoAdapter`), and the download the weekly
`geoip_refresh` task stores (`MaxMindDownloadClient.city_database`, registered by `build_worker_tasks`).
No media bucket: neither (sign-ins get no place, the task answers 501). No MaxMind credentials: no download (the task
answers 501); the locator still reads whatever database is stored.
"""
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from ..adapters.maxmind.maxmind_download_client import MaxMindDownloadClient
from ..adapters.maxmind.maxmind_geo_adapter import MaxMindGeoAdapter
from ..ports.geo_locator_port import GeoLocatorPort
from ..ports.media_storage_port import MediaStoragePort


@dataclass(frozen=True)
class GeoIp:
    locator: Optional[GeoLocatorPort]
    download: Optional[Callable[[], Awaitable[bytes]]]


def build_geoip(config: dict, media_storage: Optional[MediaStoragePort]) -> GeoIp:
    """The locator and the download over `media_storage`; the download needs `MAXMIND_ACCOUNT_ID` and
    `MAXMIND_LICENSE_KEY` (`load_settings()`)."""
    if media_storage is None:
        return GeoIp(locator=None, download=None)
    account_id, license_key = config.get("MAXMIND_ACCOUNT_ID"), config.get("MAXMIND_LICENSE_KEY")
    download = (MaxMindDownloadClient(account_id.strip(), license_key.strip()).city_database
                if account_id and license_key else None)
    return GeoIp(locator=MaxMindGeoAdapter(media_storage), download=download)
