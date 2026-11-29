"""Versioned consents (decisions/consent_records_and_legal_pages.md): which texts exist, which connector needs which
consent, and when a stored record still counts."""
from datetime import datetime, timezone

import pytest

from src.domain.consent import CURRENT_VERSIONS, ConsentKind, ConsentRecord, is_current
from src.domain.user import UserProfile

WHEN = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)


def test_every_kind_has_a_current_version():
    assert set(CURRENT_VERSIONS) == set(ConsentKind)
    assert set(CURRENT_VERSIONS.values()) == {"2026-12-01"}


@pytest.mark.parametrize("kind", list(ConsentKind))
def test_a_record_counts_only_at_the_current_version_of_its_kind(kind):
    assert is_current(kind, ConsentRecord(CURRENT_VERSIONS[kind], WHEN))
    assert not is_current(kind, ConsentRecord("2026-11-01", WHEN))
    assert not is_current(kind, None)


def test_no_consent_value_is_a_connector_kind():
    assert {kind.value for kind in ConsentKind} == {"terms", "mail", "drive"}


def test_a_profile_round_trips_its_consents_through_a_dump():
    user = UserProfile(user_id="usr-1", consents={"mail": ConsentRecord("2026-12-01", WHEN)})
    again = UserProfile(**user.model_dump())
    assert again.consents == {"mail": ConsentRecord("2026-12-01", WHEN)}
    assert UserProfile(user_id="usr-2").consents == {}
