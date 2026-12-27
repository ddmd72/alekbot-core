"""A reminder turn that ends with no reply is a success ("silent"): a conditional reminder ("tell me only if the insurer
sends a new price") ends empty on purpose, and the reminder-specific framing tells the model it may. Turn cap and failure
still tell the owner the reminder did not run. On the real `UserNotificationService` the reminder path's suffix reaches
the turn and every other caller keeps the default."""
import logging

import pytest

from src.domain.agent import AgentStatus
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import EMPTY_ANSWER_ERROR, TURN_CAP_ERROR, NotifyResult
from src.domain.ui_messages import UIMessage
from src.services.execute_reminder_task import REMINDER_FRAMING_SUFFIX
from tests.support.redelivery_world import ACCOUNT, T0, USER, RedeliveryWorld, failed, ok
from tests.unit.services.test_execute_reminder_task import EMPTY, Rig

TURN_CAP = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error=TURN_CAP_ERROR, turn_started=True)
FAILED = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error="provider down", turn_started=True)
SILENT = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error=EMPTY_ANSWER_ERROR, turn_started=True)


async def test_an_empty_one_time_reminder_is_silent_with_no_alert_no_notice_and_the_note_removed(monkeypatch, caplog):
    rig = Rig(SILENT)
    note_id = await rig.seed(monkeypatch)
    with caplog.at_level(logging.INFO):
        assert await rig.run(note_id) == ({"status": "silent"}, 200)

    assert rig.notifier.notices == []
    assert rig.order == ["ensure", "notify"]
    assert rig.doc(note_id) is None
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert f"[Worker] execute_reminder: silent note={note_id} user={USER[:8]} due={T0.isoformat()}" in caplog.messages
    assert all("water the plants" not in m for m in caplog.messages)


async def test_an_empty_recurring_reminder_is_silent_stamped_and_kept(monkeypatch):
    rig = Rig(SILENT)
    note_id = await rig.seed(monkeypatch, recurrence="FREQ=DAILY")

    assert await rig.run(note_id) == ({"status": "silent"}, 200)

    assert rig.doc(note_id).get("last_delivered_due") == T0
    assert rig.notifier.notices == []


@pytest.mark.parametrize("result,status", [(TURN_CAP, "turn_cap_final"), (FAILED, "failed_final")])
async def test_a_turn_cap_and_a_failure_still_tell_the_owner_the_reminder_did_not_run(monkeypatch, result, status):
    rig = Rig(result)
    note_id = await rig.seed(monkeypatch)

    assert await rig.run(note_id) == ({"status": status}, 200)

    assert rig.notifier.notices == [(USER, ACCOUNT, UIMessage.REMINDER_NOT_RUN, {"name": "water the plants"})]
    assert rig.doc(note_id) is None


async def test_the_reminder_path_passes_its_framing_suffix(monkeypatch):
    rig = Rig(EMPTY)
    note_id = await rig.seed(monkeypatch)

    await rig.run(note_id)

    assert rig.notifier.calls[0]["framing_suffix"] == REMINDER_FRAMING_SUFFIX


async def test_the_suffix_closes_the_framed_alert_and_another_caller_keeps_the_default():
    world = RedeliveryWorld()
    await world.set_primary_channel()
    world.router.always(ok("hi"))

    await world.notifier.notify(USER, ACCOUNT, "alert", kind=NotificationKind.REMINDER,
                                framing_suffix=REMINDER_FRAMING_SUFFIX)
    await world.notifier.notify(USER, ACCOUNT, "alert", kind=NotificationKind.REMINDER)

    assert world.router.messages[0].context["current_message_parts"][0].text == f"[System: alert{REMINDER_FRAMING_SUFFIX}]"
    assert world.router.messages[1].context["current_message_parts"][0].text == (
        "[System: alert Your response to this message will be read by the user. Inform them of the event details "
        "in your usual manner of communication.]")


async def test_only_the_reminder_kind_carries_silence_allowed_to_the_agent():
    world = RedeliveryWorld()
    await world.set_primary_channel()
    world.router.always(ok("hi"))

    await world.notifier.notify(USER, ACCOUNT, "alert", kind=NotificationKind.REMINDER)
    await world.notifier.notify(USER, ACCOUNT, "alert", kind=NotificationKind.DAILY_DIGEST)

    assert world.router.messages[0].context["silence_allowed"] is True
    assert "silence_allowed" not in world.router.messages[1].context


@pytest.mark.parametrize("error,allowed,warned", [
    (EMPTY_ANSWER_ERROR, {"kind": NotificationKind.REMINDER}, False),
    (EMPTY_ANSWER_ERROR, {"kind": NotificationKind.EXTERNAL_TASK, "post": False}, False),
    (EMPTY_ANSWER_ERROR, {"kind": NotificationKind.EXTERNAL_TASK}, True),
    ("provider down", {"kind": NotificationKind.EXTERNAL_TASK, "post": False}, True),
])
async def test_a_warning_is_logged_for_a_failure_and_for_a_silence_nobody_allowed(caplog, error, allowed, warned):
    world = RedeliveryWorld()
    await world.set_primary_channel()
    world.router.always(failed(error))

    with caplog.at_level(logging.INFO):
        result = await world.notifier.notify(USER, ACCOUNT, "alert", **allowed)

    assert result.error == error and not result.delivered
    assert any(r.levelno >= logging.WARNING for r in caplog.records) is warned
