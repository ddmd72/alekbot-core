"""A tiny GeoLite2-shaped City database, written in the test with `mmdb-writer` (`decisions/signin_location_geolite.md`).

No real GeoLite database ever enters the repository (the GeoLite EULA): every test that reads one builds this. The
places are the invented universe's: Springfield and Porto in Portugal; a sign-in from abroad names a country only.
Each record also carries what a real City record has beyond the names (coordinates, accuracy radius, postal code,
subdivision), so a test can show none of it reaches a session.
"""
from typing import Any, Dict

from mmdb_writer import MMDBWriter
from netaddr import IPSet

SPRINGFIELD_ADDRESS = "11.1.1.7"
PORTO_ADDRESS = "11.2.2.7"
ABROAD_ADDRESS = "11.3.3.7"          # a country, no city (Germany)
SPRINGFIELD_V6_ADDRESS = "2600:1::7"
UNKNOWN_ADDRESS = "11.9.9.9"         # public, not in the database
LATITUDE, LONGITUDE, POSTAL = 12.3456, -7.6543, "9999-001"

_PORTUGAL = {"geoname_id": 1, "iso_code": "PT", "names": {"en": "Portugal", "fr": "Portugal", "es": "Portugal"}}


def _record(city: Any, country: Dict[str, Any]) -> Dict[str, Any]:
    record: Dict[str, Any] = {
        "country": country, "registered_country": country,
        "location": {"latitude": LATITUDE, "longitude": LONGITUDE, "accuracy_radius": 5, "time_zone": "Etc/UTC"},
        "postal": {"code": POSTAL}, "subdivisions": [{"iso_code": "XX", "names": {"en": "Example District"}}]}
    if city is not None:
        record["city"] = {"geoname_id": 2, "names": city}
    return record


def city_database_bytes(tmp_path, *, database_type: str = "GeoLite2-City") -> bytes:
    """The bytes of a City database with the three places above (IPv4 and IPv6)."""
    writer = MMDBWriter(ip_version=6, ipv4_compatible=True, database_type=database_type, languages=["en", "es", "fr"],
                        description={"en": "test database", "es": "test database", "fr": "test database"})
    writer.insert_network(IPSet(["11.1.1.0/24", "2600:1::/32"]),
                          _record({"en": "Springfield", "fr": "Springfield", "es": "Springfield"}, _PORTUGAL))
    writer.insert_network(IPSet(["11.2.2.0/24"]), _record({"en": "Porto", "fr": "Porto", "es": "Oporto"}, _PORTUGAL))
    writer.insert_network(IPSet(["11.3.3.0/24"]), _record(None, {
        "geoname_id": 3, "iso_code": "DE", "names": {"en": "Germany", "fr": "Allemagne", "es": "Alemania"}}))
    path = tmp_path / f"{database_type}.mmdb"
    writer.to_db_file(str(path))
    return path.read_bytes()
