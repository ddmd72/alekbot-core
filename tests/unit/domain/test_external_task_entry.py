"""Where a task is created from (decision record external_task_confirmation_and_alerts)."""
import pytest

from src.domain.external_task import ExternalTask
from src.domain.external_task_entry import HELD_ENTRIES, REMINDER_RUN_ORIGIN, TaskEntry, task_entry
from src.domain.external_task_views import TaskSummary
from src.domain.voice_errand import ASK_ALEK_RUN_ORIGIN, SEND_TO_CHAT_RUN_ORIGIN


def test_the_entry_is_chat_voice_or_reminder_and_nothing_else():
    assert {e.value for e in TaskEntry} == {"chat", "voice", "reminder"}
    assert TaskEntry("chat") is TaskEntry.CHAT and TaskEntry.REMINDER == "reminder"
    assert TaskEntry("voice") is TaskEntry.VOICE


def test_neither_the_task_nor_its_summary_carries_a_taint_field():
    assert "created_tainted" not in ExternalTask.model_fields
    assert "created_tainted" not in TaskSummary.__dataclass_fields__


@pytest.mark.parametrize("context,expected", [
    ({"interactive_delivery": True}, TaskEntry.CHAT),
    ({"run_origin": REMINDER_RUN_ORIGIN}, TaskEntry.REMINDER),
    ({"interactive_delivery": True, "run_origin": REMINDER_RUN_ORIGIN}, TaskEntry.CHAT),    # a present owner wins
    ({"run_origin": "background:daily_email_review"}, None),
    ({"run_origin": "background:external_task_deliver"}, None),
    ({"run_origin": "voice:delegate"}, None),
    ({"interactive_delivery": None, "run_origin": None}, None),
    ({}, None),
])
def test_the_entry_comes_from_the_run_context_only(context, expected):
    assert task_entry(context) is expected


# --- the voice entry (decision record external_task_voice_entry) ------------------------------------------------------

@pytest.mark.parametrize("origin", [ASK_ALEK_RUN_ORIGIN, SEND_TO_CHAT_RUN_ORIGIN])
def test_the_owners_request_in_a_voice_call_is_the_voice_entry_and_waits_like_a_chat_turn(origin):
    assert task_entry({"run_origin": origin}) is TaskEntry.VOICE
    assert TaskEntry.VOICE in HELD_ENTRIES and TaskEntry.CHAT in HELD_ENTRIES
    assert TaskEntry.REMINDER not in HELD_ENTRIES


@pytest.mark.parametrize("context,expected", [
    ({"run_origin": "voice:delegate"}, None),                                     # Lelik's own delegate: never
    ({"run_origin": "voice:"}, None),                                             # no prefix match
    ({"run_origin": f"{ASK_ALEK_RUN_ORIGIN} "}, None),
    ({"run_origin": [ASK_ALEK_RUN_ORIGIN]}, None),                                # not a string
    ({"interactive_delivery": True, "run_origin": SEND_TO_CHAT_RUN_ORIGIN}, TaskEntry.CHAT),   # a present owner wins
])
def test_only_the_gateways_two_origins_are_the_voice_entry(context, expected):
    assert task_entry(context) is expected
