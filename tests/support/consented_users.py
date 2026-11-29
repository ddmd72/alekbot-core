"""A user store whose every user has accepted every consent at its current version: for a test that exercises the
connect routes and is not about the consent gate (the gate is `tests/unit/web/test_connect_consent_gate.py`)."""
from datetime import datetime, timezone

from src.domain.consent import CURRENT_VERSIONS, ConsentRecord
from src.domain.user import UserProfile


class ConsentedUsers:
    async def get_user(self, user_id: str) -> UserProfile:
        now = datetime.now(timezone.utc)
        return UserProfile(user_id=user_id, consents={k.value: ConsentRecord(v, now) for k, v in CURRENT_VERSIONS.items()})
