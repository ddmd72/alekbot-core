"""The sign-in place read from one GeoLite2 City record: city and country names in the user's language (English where
the record has none in it), nothing finer, and only with a country."""
import pytest

from src.domain.sign_in_place import MAX_NAME_CHARS, SignInPlace, place_from_record, place_text

PORTO = {"city": {"names": {"en": "Porto", "es": "Oporto", "fr": "Porto"}},
         "country": {"iso_code": "PT", "names": {"en": "Portugal", "es": "Portugal", "fr": "Portugal"}},
         "location": {"latitude": 12.3456, "longitude": -7.6543, "accuracy_radius": 5},
         "postal": {"code": "9999-001"}, "subdivisions": [{"names": {"en": "Example District"}}]}


@pytest.mark.parametrize("language, expected", [
    ("en", SignInPlace("Porto", "Portugal")),
    ("es", SignInPlace("Oporto", "Portugal")),
    ("uk", SignInPlace("Porto", "Portugal")),     # GeoLite has no Ukrainian names: English
])
def test_the_names_are_in_the_language_or_english(language, expected):
    assert place_from_record(PORTO, language) == expected


def test_only_the_city_and_country_names_are_kept():
    place = place_from_record(PORTO, "en")
    assert set(vars(place)) == {"city", "country"}
    assert "12.3456" not in repr(place) and "9999" not in repr(place) and "District" not in repr(place)


@pytest.mark.parametrize("record", [
    None, "Portugal", {}, {"city": {"names": {"en": "Springfield"}}},
    {"city": {"names": {"en": "Springfield"}}, "country": {"names": {}}},
    {"country": {"names": {"de": "Portugal"}}},
])
def test_no_country_name_gives_no_place(record):
    assert place_from_record(record, "en") is None


def test_a_country_without_a_city_is_a_place_with_the_country_only():
    assert place_from_record({"country": {"names": {"en": "Germany"}}}, "fr") == SignInPlace(None, "Germany")


def test_markup_and_control_characters_are_dropped_and_a_name_is_capped():
    record = {"city": {"names": {"en": "<b>Spring\nfield</b>&"}}, "country": {"names": {"en": "P" * 300}}}
    place = place_from_record(record, "en")
    assert place.city == "bSpringfield/b"
    assert place.country == "P" * MAX_NAME_CHARS


@pytest.mark.parametrize("city, country, text", [
    ("Springfield", "Portugal", "Springfield, Portugal"),
    (None, "Germany", "Germany"),
    ("Springfield", None, None),
    (None, None, None),
])
def test_the_place_text_has_three_shapes(city, country, text):
    assert place_text(city, country) == text
