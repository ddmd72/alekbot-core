"""`HTTPModeAdapter.handle_queued_event`: the session lock is released at the long-turn mark and again in the
worker's `finally`. The second release must be a no-op, never freeing the lock a waiter has just taken."""
import asyncio
import weakref
from types import SimpleNamespace

from src.adapters.slack.http_adapter import HTTPModeAdapter
from src.domain.language import LanguageCode

SESSION = "u1:D1"


def _event(event_id: str, ts: str) -> dict:
    return {"session_id": SESSION, "event": {"event_id": event_id, "event": {
        "type": "message", "text": "hi", "channel": "D1", "user": "U1", "ts": ts}}}


async def test_second_release_does_not_free_the_lock_a_waiter_took_at_the_mark():
    mark = asyncio.Event()
    end_first = asyncio.Event()
    end_second = asyncio.Event()
    entered_second = asyncio.Event()
    seen = {}

    async def handle_message(context, channel):
        if context.metadata["origin_message_id"] == "1.1":
            await mark.wait()
            await channel.on_long_turn()          # the first release, at the mark
            await end_first.wait()
        else:
            entered_second.set()
            await end_second.wait()

    async def authorize(platform, platform_user_id):
        return SimpleNamespace(action="allow", message=None, user=SimpleNamespace(
            user_id="u1", account_id="a1", display_name="Alex Doe"))

    adapter = object.__new__(HTTPModeAdapter)
    adapter.conversation_handler = SimpleNamespace(handle_message=handle_message)
    adapter.iam_service = SimpleNamespace(authorize=authorize)
    adapter.app = SimpleNamespace(client=object())
    adapter.slack_bot_token = "xoxb-test"
    adapter._localization = None
    adapter._session_locks = weakref.WeakValueDictionary()

    async def resolve(user_id):
        return LanguageCode.EN
    adapter._resolve_language = resolve  # type: ignore[method-assign]

    first = asyncio.create_task(adapter.handle_queued_event(_event("E1", "1.1"), {}))
    for _ in range(200):
        if SESSION in adapter._session_locks and adapter._session_locks[SESSION].locked():
            break
        assert not first.done(), first.result()
        await asyncio.sleep(0)
    lock = adapter._session_locks[SESSION]
    waiter = asyncio.create_task(adapter.handle_queued_event(_event("E2", "2.2"), {}))
    await asyncio.sleep(0.05)
    assert not entered_second.is_set()            # queued behind the first turn

    mark.set()                                    # the mark releases the lock; the waiter takes it
    await asyncio.wait_for(entered_second.wait(), 5)
    end_first.set()                               # the first turn ends: its finally releases a second time
    assert (await asyncio.wait_for(first, 5))[1] == 200
    assert lock.locked()                          # still the waiter's, not freed by the stale release

    end_second.set()
    assert (await asyncio.wait_for(waiter, 5))[1] == 200
    assert not lock.locked()
