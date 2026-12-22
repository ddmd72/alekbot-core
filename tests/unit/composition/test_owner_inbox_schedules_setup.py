"""The boxes' schedule rows of Cabinet Settings (`OwnerInbox.schedules`, owner_inbox_setup.py): one per type this process
built, in registration order, and none without the users."""
from types import SimpleNamespace

from src.composition import owner_inbox_setup
from src.composition.owner_inbox_setup import build_owner_inbox
from tests.support.owner_inbox_store import owner_inbox_env, owner_inbox_store
from tests.unit.composition.test_owner_inbox_setup import ABSENT, BANK, POLICY, InboxTypeRegistration, _Scripted

PARCEL = InboxTypeRegistration("parcel_notice", POLICY, lambda deps: _Scripted("parcel_notice"))


def _build(users):
    store = owner_inbox_store()
    return build_owner_inbox(store.db, owner_inbox_env(), container=SimpleNamespace(config_service=object()),
                             ops=SimpleNamespace(task_queue=object()), owner_zones=object(), users=users)


def test_the_schedules_serve_every_built_box_in_registration_order_and_no_box_left_out(monkeypatch):
    monkeypatch.setattr(owner_inbox_setup, "OWNER_INBOX_TYPES", (PARCEL, ABSENT, BANK))

    inbox = _build(users=object())

    assert inbox is not None and inbox.schedules is not None
    assert inbox.schedules.boxes == ("parcel_notice", "bank_transaction")


def test_without_the_users_there_are_no_schedule_rows(monkeypatch):
    monkeypatch.setattr(owner_inbox_setup, "OWNER_INBOX_TYPES", (BANK,))

    inbox = _build(users=None)

    assert inbox is not None and inbox.schedules is None


class _PressOnly(_Scripted):
    @property
    def policy(self):
        from src.domain.coaching_types.learning.lesson_call import LESSON_CALL_POLICY
        return LESSON_CALL_POLICY


def test_a_press_only_box_has_no_schedule_row(monkeypatch):
    # decisions/lesson_calls_in_owner_inbox.md: a press-only box (the lesson calls) is on no clock and has nothing to set.
    calls = InboxTypeRegistration("lesson_call", POLICY, lambda deps: _PressOnly("lesson_call"))
    monkeypatch.setattr(owner_inbox_setup, "OWNER_INBOX_TYPES", (PARCEL, calls, BANK))

    inbox = _build(users=object())

    assert inbox is not None and inbox.schedules is not None
    assert inbox.schedules.boxes == ("parcel_notice", "bank_transaction")
    assert "lesson_call" in inbox.types
