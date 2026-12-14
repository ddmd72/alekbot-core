"""GeoLocatorPort — where an internet address is, as a city and a country: the sign-in place of a device session
(CABINET_DEVICE_SESSIONS_RFC §7.5, amended 2026-12-14; `decisions/signin_location_geolite.md`).

Implementations:
  MaxMindGeoAdapter — a local GeoLite2 City database, read from the media bucket.
"""
from abc import ABC, abstractmethod
from typing import Optional

from ..domain.sign_in_place import SignInPlace


class GeoLocatorPort(ABC):
    """Names the city and country of an address; never anything finer."""

    @abstractmethod
    async def locate(self, address: str, language: str) -> Optional[SignInPlace]:
        """The place of `address` (an IPv4 or IPv6 address as text), its names in `language` (`en` where the source
        has none in it). None when the address is not a public one, the source does not know it, or the source is
        unavailable. Never raises: a sign-in must not fail on it. The address is never stored or logged."""
