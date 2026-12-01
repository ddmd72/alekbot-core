"""ProjectOwnerAccess (PROJECT_CHANNELS_RFC §5.1): the owner, read fresh, must exist, be active and be on the whitelist."""
from types import SimpleNamespace

import pytest

from src.domain.whitelist import WhitelistEntry
from src.services.project_owner_access import ProjectOwnerAccess


class Users:
    def __init__(self, user=None, fail=False) -> None:
        self.user, self.fail = user, fail

    async def get_user(self, user_id):
        if self.fail:
            raise RuntimeError("down")
        return self.user


class Whitelist:
    def __init__(self, entry, fail=False) -> None:
        self.entry, self.fail = entry, fail

    async def get_whitelist(self):
        if self.fail:
            raise RuntimeError("down")
        return self.entry


OPEN = WhitelistEntry(allowed_emails={"owner@example.com"}, allowed_domains=set())


def user(**over):
    return SimpleNamespace(**{"is_active": True, "email": "owner@example.com", **over})


@pytest.mark.parametrize("users, whitelist, expected", [
    (Users(user()), Whitelist(OPEN), True),
    (Users(user(email="Owner@Example.com")), Whitelist(OPEN), True),
    (Users(None), Whitelist(OPEN), False),                                          # no such owner
    (Users(user(is_active=False)), Whitelist(OPEN), False),                         # locked
    (Users(user(email=None)), Whitelist(OPEN), False),
    (Users(user()), Whitelist(WhitelistEntry(set(), set())), False),                # removed from the whitelist
    (Users(user(), fail=True), Whitelist(OPEN), False),                             # a read error is a refusal
    (Users(user()), Whitelist(OPEN, fail=True), False),
])
async def test_the_owner_is_allowed_only_when_active_and_whitelisted(users, whitelist, expected):
    assert await ProjectOwnerAccess(users, whitelist).allowed("u1") is expected
