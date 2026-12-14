"""SignInPlace — where a device session signed in, as a person names it: a city and a country, never finer
(CABINET_DEVICE_SESSIONS_RFC §7.5, amended 2026-12-14; `decisions/signin_location_geolite.md`).

Pure. `place_from_record` reads one record of a GeoLite2 City database (the `maxminddb` reader's dict) and keeps only
the names of the city and the country, in one language. The record's coordinates, accuracy radius, postal code and
subdivisions are dropped here, so nothing finer than a city can reach a stored session (the GeoLite EULA forbids
locating a person or a street address). GeoLite carries names in `en`, `fr` and `es` among others but not in `uk`: a
language without a name falls back to `en`. A record without a country gives no place: a city alone does not tell the
owner where the device signed in.

The names are a third party's data, not input of the caller, but they reach chat text and a page: control characters
and the markup characters `<`, `>`, `&` are dropped and a name is cut at `MAX_NAME_CHARS`.

`GEOIP_DATABASE_KEY` is the one object of the media bucket that holds the database: the weekly `geoip_refresh` task
overwrites it and the lookup adapter reads it.
"""
from dataclasses import dataclass
from typing import Any, Mapping, Optional

GEOIP_DATABASE_KEY = "geoip/GeoLite2-City.mmdb"
FALLBACK_LANGUAGE = "en"
MAX_NAME_CHARS = 80
_DROPPED = frozenset("<>&")


@dataclass(frozen=True)
class SignInPlace:
    """The city (None when the database knows only the country) and the country of a sign-in."""
    city: Optional[str]
    country: str


def _clean(name: Any) -> Optional[str]:
    if not isinstance(name, str):
        return None
    kept = "".join(ch for ch in name if ch.isprintable() and ch not in _DROPPED)
    text = " ".join(kept.split())[:MAX_NAME_CHARS].strip()
    return text or None


def _name(part: Any, language: str) -> Optional[str]:
    """The name of a record part (`city` or `country`) in `language`, else in English; None when it has neither."""
    names = part.get("names") if isinstance(part, Mapping) else None
    if not isinstance(names, Mapping):
        return None
    return _clean(names.get(language)) or _clean(names.get(FALLBACK_LANGUAGE))


def place_from_record(record: Any, language: str) -> Optional[SignInPlace]:
    """The city and country names of a GeoLite2 City `record` in `language` (`en` where it has none); None for no
    record or a record without a country name."""
    if not isinstance(record, Mapping):
        return None
    country = _name(record.get("country"), language)
    if country is None:
        return None
    return SignInPlace(city=_name(record.get("city"), language), country=country)


def place_text(city: Optional[str], country: Optional[str]) -> Optional[str]:
    """"City, Country", or "Country" alone, or None when the country is unknown (a city alone is never shown)."""
    if not country:
        return None
    return f"{city}, {country}" if city else country
