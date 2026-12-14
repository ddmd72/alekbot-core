"""Opening a GeoLite2 City database: shared by the lookup adapter and the download client, so both accept exactly the
same file (`decisions/signin_location_geolite.md`)."""
import io
from typing import Any

import maxminddb

CITY_DATABASE_TYPE = "GeoLite2-City"


def open_city_database(data: bytes) -> Any:
    """A `maxminddb` reader over `data` in memory mode; ValueError when it is not a GeoLite2 City database."""
    reader = maxminddb.open_database(io.BytesIO(data), maxminddb.MODE_FD)
    database_type = reader.metadata().database_type
    if database_type != CITY_DATABASE_TYPE:
        reader.close()
        raise ValueError(f"not a {CITY_DATABASE_TYPE} database: {database_type!r}")
    return reader
