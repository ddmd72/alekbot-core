"""GoogleGeocodingAdapter reads the country code of the first result at the HTTP boundary."""
import pytest

from src.adapters.google_geocoding_adapter import GEOCODE_URL, GoogleGeocodingAdapter
from tests.support import http_boundary_fake

ADDRESS = "Main Street, Springfield"


@pytest.fixture
def fake(monkeypatch):
    return http_boundary_fake.install(monkeypatch)


async def _lookup():
    return await GoogleGeocodingAdapter("geo-key-test").look_up(41.1, -8.6)


def _with_country(short_name):
    return {"status": "OK", "results": [{"formatted_address": ADDRESS, "address_components": [
        {"long_name": "Springfield", "short_name": "Springfield", "types": ["locality"]},
        {"long_name": "Portugal", "short_name": short_name, "types": ["country", "political"]}]}]}


async def test_the_country_component_gives_an_uppercase_two_letter_code(fake):
    fake.route("GET", GEOCODE_URL, 200, _with_country("pt"))
    place = await _lookup()
    assert place.country_code == "PT" and place.address == ADDRESS


@pytest.mark.parametrize("body", [
    {"status": "OK", "results": [{"formatted_address": ADDRESS}]},
    _with_country("PRT"),
    _with_country(7),
    {"status": "OK", "results": [{"formatted_address": ADDRESS, "address_components": "x"}]},
])
async def test_a_missing_or_odd_country_is_none(fake, body):
    fake.route("GET", GEOCODE_URL, 200, body)
    place = await _lookup()
    assert place.country_code is None and place.address == ADDRESS
