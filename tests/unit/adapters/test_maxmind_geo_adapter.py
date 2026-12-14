"""MaxMindGeoAdapter over a tiny GeoLite2-shaped database written in the test (`tests/support/geoip_test_db.py`) and an
in-memory media bucket: the city and country of a public address, never anything finer; nothing (and no raise) for an
unknown or non-public address, a missing or broken database, or a reader error; the database is loaded once, again a
day later, and a failed load keeps the reader it had. The address never reaches a log line."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

import pytest

from src.adapters.maxmind.maxmind_geo_adapter import MaxMindGeoAdapter
from src.domain.sign_in_place import GEOIP_DATABASE_KEY, SignInPlace
from tests.support.geoip_test_db import (ABROAD_ADDRESS, PORTO_ADDRESS, SPRINGFIELD_ADDRESS, SPRINGFIELD_V6_ADDRESS,
                                         UNKNOWN_ADDRESS, city_database_bytes)
from tests.support.task_file_fakes import InMemoryMediaStorage

T0 = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class CountingStorage(InMemoryMediaStorage):
    def __init__(self) -> None:
        super().__init__()
        self.fetches = 0

    async def fetch(self, key: str) -> bytes:
        self.fetches += 1
        return await super().fetch(key)


@pytest.fixture
def world(tmp_path):
    storage, clock = CountingStorage(), Clock()
    storage.objects[GEOIP_DATABASE_KEY] = (city_database_bytes(tmp_path), "application/octet-stream")
    return storage, clock, MaxMindGeoAdapter(storage, clock=clock)


@pytest.mark.parametrize("address, language, place", [
    (SPRINGFIELD_ADDRESS, "en", SignInPlace("Springfield", "Portugal")),
    (SPRINGFIELD_V6_ADDRESS, "en", SignInPlace("Springfield", "Portugal")),
    (PORTO_ADDRESS, "es", SignInPlace("Oporto", "Portugal")),
    (PORTO_ADDRESS, "uk", SignInPlace("Porto", "Portugal")),
    (ABROAD_ADDRESS, "en", SignInPlace(None, "Germany")),
])
async def test_a_known_address_gives_its_city_and_country(world, address, language, place):
    _, _, adapter = world
    assert await adapter.locate(address, language) == place


@pytest.mark.parametrize("address", [UNKNOWN_ADDRESS, "10.0.0.1", "127.0.0.1", "192.168.1.9", "::1", "unknown",
                                     "", "not an address", "11.1.1.7, 11.2.2.7"])
async def test_an_unknown_or_non_public_address_gives_nothing(world, address):
    _, _, adapter = world
    assert await adapter.locate(address, "en") is None


async def test_a_non_public_address_never_loads_the_database(world):
    storage, _, adapter = world
    await adapter.locate("10.0.0.1", "en")
    assert storage.fetches == 0


async def test_the_database_is_loaded_once_and_again_after_a_day(world):
    storage, clock, adapter = world
    places = await asyncio.gather(*(adapter.locate(SPRINGFIELD_ADDRESS, "en") for _ in range(5)))
    clock.now = T0 + timedelta(hours=23)
    await adapter.locate(PORTO_ADDRESS, "en")
    assert storage.fetches == 1
    assert places == [SignInPlace("Springfield", "Portugal")] * 5

    clock.now = T0 + timedelta(days=1)
    assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") == SignInPlace("Springfield", "Portugal")
    assert storage.fetches == 2


async def test_a_missing_database_gives_nothing_and_is_tried_again_after_the_retry_wait(tmp_path, caplog):
    storage, clock = CountingStorage(), Clock()
    adapter = MaxMindGeoAdapter(storage, clock=clock)

    assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") is None
    clock.now = T0 + MaxMindGeoAdapter.RETRY_AFTER - timedelta(seconds=1)
    assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") is None
    assert storage.fetches == 1

    storage.objects[GEOIP_DATABASE_KEY] = (city_database_bytes(tmp_path), "")
    clock.now = T0 + MaxMindGeoAdapter.RETRY_AFTER
    assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") == SignInPlace("Springfield", "Portugal")
    assert storage.fetches == 2


@pytest.mark.parametrize("stored", [b"not a database", b""])
async def test_a_broken_database_gives_nothing_and_logs_an_error(stored, caplog):
    storage = CountingStorage()
    storage.objects[GEOIP_DATABASE_KEY] = (stored, "")
    adapter = MaxMindGeoAdapter(storage, clock=Clock())
    with caplog.at_level(logging.ERROR):
        assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") is None
    assert "database not loaded" in caplog.text


async def test_a_database_of_another_type_is_refused(tmp_path):
    storage = CountingStorage()
    storage.objects[GEOIP_DATABASE_KEY] = (city_database_bytes(tmp_path, database_type="GeoLite2-Country"), "")
    assert await MaxMindGeoAdapter(storage, clock=Clock()).locate(SPRINGFIELD_ADDRESS, "en") is None


async def test_a_failed_reload_keeps_the_reader_it_had(world):
    storage, clock, adapter = world
    assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") is not None
    storage.objects[GEOIP_DATABASE_KEY] = (b"broken", "")
    clock.now = T0 + timedelta(days=1)
    assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") == SignInPlace("Springfield", "Portugal")


async def test_a_reader_error_gives_nothing_and_the_log_never_carries_the_address(world, caplog, monkeypatch):
    _, _, adapter = world
    await adapter.locate(PORTO_ADDRESS, "en")

    class Exploding:
        def get(self, ip_address):
            raise ValueError(f"cannot read {ip_address}")

    monkeypatch.setattr(adapter, "_reader", Exploding())
    with caplog.at_level(logging.DEBUG):
        assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") is None
    assert "lookup failed" in caplog.text
    assert SPRINGFIELD_ADDRESS not in caplog.text and PORTO_ADDRESS not in caplog.text


async def test_a_caller_that_stops_waiting_does_not_cancel_the_load(world):
    storage, _, adapter = world
    gate = asyncio.Event()
    fetch = storage.fetch

    async def slow_fetch(key):
        await gate.wait()
        return await fetch(key)

    storage.fetch = slow_fetch
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(adapter.locate(SPRINGFIELD_ADDRESS, "en"), 0.05)
    gate.set()
    await asyncio.sleep(0.05)
    storage.fetch = fetch
    assert await adapter.locate(SPRINGFIELD_ADDRESS, "en") == SignInPlace("Springfield", "Portugal")
    assert storage.fetches == 1
