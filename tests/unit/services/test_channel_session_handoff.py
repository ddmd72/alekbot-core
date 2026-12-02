"""ChannelSessionHandoff (PROJECT_CHANNELS_RFC §5.6): a bound channel's ordinary session goes to the consolidation
route whole, oldest first, in chunks of the batch size, each cut only after its hand-off; the real session store on
the evaluating Firestore fake, a recording route."""
from types import SimpleNamespace
from typing import List

import pytest

from src.adapters.firestore_session_store import FirestoreSessionStore
from src.domain.llm import Message, MessagePart
from src.services.channel_session_handoff import ChannelSessionHandoff, HandoffResult

SESSION = "u1:C0PROJ1"


class Route:
    def __init__(self, fail_on: int = 0) -> None:
        self.chunks: List[List[str]] = []
        self.fail_on = fail_on

    async def __call__(self, user_id: str, session_id: str, messages: List[Message]) -> None:
        assert (user_id, session_id) == ("u1", SESSION)
        if self.fail_on and len(self.chunks) + 1 == self.fail_on:
            self.fail_on = 0
            raise RuntimeError("queue down")
        self.chunks.append([m.parts[0].text for m in messages])


async def _batch() -> int:
    return 2


@pytest.fixture
async def store(kit_db):
    sessions = FirestoreSessionStore(kit_db(), collection_prefix="eval_", max_history_length=50, batch_size=10)
    messages = [Message(role="user" if i % 2 == 0 else "model", parts=[MessagePart(text=f"m{i}")],
                        created_at=1_790_000_000.0 + i) for i in range(5)]
    await sessions.append_messages_batch(SESSION, messages, owner_id="u1", raise_on_error=True)
    return sessions


async def _texts(sessions: FirestoreSessionStore) -> List[str]:
    return [m.parts[0].text for m in (await sessions.load_session(SESSION)).history]


async def test_the_whole_session_goes_oldest_first_in_batches_and_is_cut(store):
    route = Route()
    result = await ChannelSessionHandoff(store, route, _batch).hand_off("u1", SESSION)
    assert result == HandoffResult(handed=5, left=0)
    assert route.chunks == [["m0", "m1"], ["m2", "m3"], ["m4"]]
    assert await _texts(store) == []


async def test_a_failing_chunk_stops_the_hand_off_and_a_repeat_hands_the_rest(store):
    route = Route(fail_on=2)
    handoff = ChannelSessionHandoff(store, route, _batch)
    assert await handoff.hand_off("u1", SESSION) == HandoffResult(handed=2, left=3)
    assert await _texts(store) == ["m2", "m3", "m4"]
    assert await handoff.hand_off("u1", SESSION) == HandoffResult(handed=3, left=0)
    assert route.chunks == [["m0", "m1"], ["m2", "m3"], ["m4"]]


async def test_an_empty_session_calls_nothing(kit_db):
    route = Route()
    sessions = FirestoreSessionStore(kit_db(), collection_prefix="eval_")
    assert await ChannelSessionHandoff(sessions, route, _batch).hand_off("u1", SESSION) == HandoffResult(0, 0)
    assert route.chunks == []


async def test_a_session_changed_under_the_cut_stops_and_counts_the_rest(store, caplog):
    class Moving(FirestoreSessionStore):
        async def remove_head(self, session_id, messages):
            return False

    moving = Moving.__new__(Moving)
    moving.__dict__.update(store.__dict__)
    result = await ChannelSessionHandoff(moving, Route(), _batch).hand_off("u1", SESSION)
    assert result == HandoffResult(handed=0, left=5)
    assert "changed meanwhile" in caplog.text


async def test_a_batch_size_below_one_hands_one_message_at_a_time(store):
    async def zero() -> int:
        return 0
    route = Route()
    await ChannelSessionHandoff(store, route, zero).hand_off("u1", SESSION)
    assert route.chunks == [["m0"], ["m1"], ["m2"], ["m3"], ["m4"]]


# ------------------------------------------------------------------------------------------------ other users' sessions

class _Users:
    def __init__(self, *ids: str, fails: bool = False) -> None:
        self.ids, self.fails = ids, fails

    async def list_users(self):
        if self.fails:
            raise RuntimeError("users down")
        return [SimpleNamespace(user_id=i) for i in self.ids]


class _RouteAny:
    def __init__(self, fail_for: str = "") -> None:
        self.sent: List[tuple] = []
        self.fail_for = fail_for

    async def __call__(self, user_id: str, session_id: str, messages: List[Message]) -> None:
        if user_id == self.fail_for:
            raise RuntimeError("queue down")
        self.sent.append((user_id, session_id, [m.parts[0].text for m in messages]))


async def _seed_user(sessions: FirestoreSessionStore, user: str, texts: List[str]) -> None:
    messages = [Message(role="user", parts=[MessagePart(text=t)], created_at=1_790_000_000.0 + i)
                for i, t in enumerate(texts)]
    await sessions.append_messages_batch(f"{user}:C0PROJ1", messages, owner_id=user, raise_on_error=True)


async def test_other_users_sessions_are_handed_off_through_their_own_ids_and_the_owners_is_left(store):
    await _seed_user(store, "u2", ["a0"])
    route = _RouteAny()
    await ChannelSessionHandoff(store, route, _batch, _Users("u1", "u2", "u3")).hand_off_others("u1", "C0PROJ1")
    assert route.sent == [("u2", "u2:C0PROJ1", ["a0"])]
    assert (await store.load_session("u2:C0PROJ1")).history == []
    assert len(await _texts(store)) == 5


async def test_without_a_user_lookup_or_when_it_fails_nothing_is_handed_off_and_nothing_raises(store):
    route = _RouteAny()
    await ChannelSessionHandoff(store, route, _batch).hand_off_others("u1", "C0PROJ1")
    await ChannelSessionHandoff(store, route, _batch, _Users("u2", fails=True)).hand_off_others("u1", "C0PROJ1")
    assert route.sent == []


async def test_a_failing_hand_off_of_one_user_does_not_stop_the_next_and_is_logged(store, caplog):
    await _seed_user(store, "u2", ["a0"])
    await _seed_user(store, "u3", ["b0"])
    route = _RouteAny(fail_for="u2")
    await ChannelSessionHandoff(store, route, _batch, _Users("u2", "u3")).hand_off_others("u1", "C0PROJ1")
    assert route.sent == [("u3", "u3:C0PROJ1", ["b0"])]
    assert len((await store.load_session("u2:C0PROJ1")).history) == 1
    assert "for u2 left 1 messages" in caplog.text


async def test_a_hand_off_that_raises_for_one_user_is_logged_and_does_not_stop_the_next(store, caplog):
    await _seed_user(store, "u2", ["a0"])
    await _seed_user(store, "u3", ["b0"])
    reads = []

    async def batch() -> int:
        reads.append(1)
        if len(reads) == 1:
            raise RuntimeError("config down")
        return 2
    route = _RouteAny()
    await ChannelSessionHandoff(store, route, batch, _Users("u2", "u3")).hand_off_others("u1", "C0PROJ1")
    assert route.sent == [("u3", "u3:C0PROJ1", ["b0"])]
    assert "for u2 failed" in caplog.text
