"""The companion call's end-of-call consumer (`build_voice_summary_consumer`): a call leaves a trace only for what the
caller brought into it (decisions/lelik_call_summary_keep.md). A call in which the caller said nothing never reaches
the summarizer; keep=false posts nothing and writes no history pair; keep=true writes the pair to the history and posts nothing to the chat; a kept note, with the call's place, then goes to the owner's memory inbox as one item from the system's call source,
and nothing the inbox does can touch the history write. The real UserNotificationService delivers and the real
MemoryInboxService stores over the real inbox store on the evaluating fake; the channel, the session store and the stores
behind the notifications only record."""
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import AsyncMock

import pytest

from src.composition.voice_call_summary import build_voice_summary_consumer
from src.domain.billing import BillingAccount
from src.domain.memory_inbox import LELIK_CALL_CLIENT, Basis
from src.domain.notification import NotificationChannel
from src.domain.secret_digest import fingerprint
from src.domain.user import UserBotConfig, UserProfile
from src.domain.voice_call_note import CALL_NOTE_PREFIX, CALL_NOTE_SUBMISSION_HEAD, call_event_from_turns
from src.domain.voice_ticket_keys import call_kind_key
from src.ports.companion_extractor_port import CompanionExtractorPort
from src.ports.notification_state_port import NotificationStatePort
from src.services.memory_inbox_service import MemoryInboxService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from src.services.user_notification_service import UserNotificationService
from tests.support.memory_inbox_store import inbox_store

_USER = "user-1"
_ACCOUNT = "acc-1"
_CHANNEL = "C0123456"
_CALL = "ticket-1"
_KEY = b"k" * 32
_NOTE = "You want a nudge on Friday to call Lukas Weber about the Q3 budget, deal."
_TURNS = [
    {"request_text": "", "response_text": "Hi! Did the Q3 budget get sorted?",
     "started_at": "2026-09-22T20:07:00+00:00", "ended_at": "2026-09-22T20:07:10+00:00"},
    {"request_text": "Remind me on Friday to call Lukas Weber about it.", "response_text": "Deal, Friday it is.",
     "started_at": "2026-09-22T20:07:10+00:00", "ended_at": "2026-09-22T20:09:00+00:00"},
]


class _Extractor(CompanionExtractorPort):
    def __init__(self, result: Dict[str, Any]):
        self.result = result
        self.calls: List[tuple] = []

    async def extract(self, companion_type, account_id, created_by_user_id, messages):
        self.calls.append((companion_type, account_id, created_by_user_id, messages))
        return self.result


class _Store:
    def __init__(self, records: Dict[str, Any]):
        self.records = records

    async def get(self, key):
        return self.records.get(key)


class _Channel:
    def __init__(self):
        self.sent: List[str] = []

    async def send_long_text(self, text):
        self.sent.append(text)


class _ChannelFactory:
    def __init__(self, channel):
        self.channel = channel

    def create(self, platform, channel_id):
        return self.channel


class _SessionStore:
    def __init__(self):
        self.batches: List[dict] = []

    async def append_messages_batch(self, session_id, owner_id, messages):
        self.batches.append({"session_id": session_id, "owner_id": owner_id, "messages": messages})


_PLACE = "nearest street address Main Square, Springfield; the position is within Springfield"
_NOW = datetime(2026, 9, 22, 20, 10, tzinfo=timezone.utc)


class _Accounts:
    async def get_account(self, account_id):
        return BillingAccount(account_id=account_id, iam_policy={_USER: "owner"})


class _Users:
    async def get_user(self, user_id):
        return UserProfile(user_id=user_id, account_id=_ACCOUNT, config=UserBotConfig(timezone="Europe/Berlin"))


class _FailingInbox:
    async def submit(self, **kwargs):
        raise RuntimeError("inbox store down")


def _world(result: Dict[str, Any], inbox: Any = "real"):
    state = AsyncMock(spec=NotificationStatePort)
    state.get_primary.return_value = None
    state.get.return_value = NotificationChannel(user_id=_USER, platform="slack", channel_id=_CHANNEL,
                                                 updated_at=datetime(2026, 1, 1))
    channel, sessions = _Channel(), _SessionStore()
    notifications = UserNotificationService(state_repo=state, channel_factory=_ChannelFactory(channel),
                                            coordinator=AsyncMock(), notification_sla={}, session_store=sessions)
    extractor = _Extractor(result)
    user_repo = SimpleNamespace(get_user=AsyncMock(return_value=SimpleNamespace(config=SimpleNamespace(timezone="UTC"))))
    store = _Store({call_kind_key(_KEY, _CALL): {"call_kind": "web"}})
    inbox_db = inbox_store()
    service = inbox
    if inbox == "real":
        service = MemoryInboxService(store=inbox_db.repo, task_queue=None,
                                     owner_zones=OwnerTimezoneResolver(_Accounts(), _Users()), clock=lambda: _NOW)
    consume = build_voice_summary_consumer(extractor=extractor, user_repo=user_repo, ephemeral_store=store,
                                           digest_key=_KEY, notification_service=notifications, memory_inbox=service)
    return SimpleNamespace(consume=consume, extractor=extractor, channel=channel, sessions=sessions, inbox=inbox_db)


async def _end(world, turns=_TURNS, **place):
    await world.consume(call_id=_CALL, user_id=_USER, account_id=_ACCOUNT, transcript_text="", turns=turns, **place)


async def _submitted(world):
    return await world.inbox.repo.received(_USER, 40)


@pytest.mark.parametrize("turns", [
    [],
    [{"request_text": "", "response_text": "Hi! Did the Q3 budget get sorted?"}],
    [{"request_text": "  \n", "response_text": "Hello? I can't hear you."}, {"response_text": "I'll let you go."}],
])
async def test_a_call_without_a_word_of_the_caller_never_reaches_the_summarizer(turns, caplog):
    world = _world({"records": [], "keep": True, "title": "Budget", "summary": _NOTE})
    with caplog.at_level(logging.INFO):
        await _end(world, turns)
    assert world.extractor.calls == []
    assert world.channel.sent == [] and world.sessions.batches == []
    assert any(fingerprint(_CALL) in r.getMessage() and "said nothing" in r.getMessage() for r in caplog.records)


async def test_keep_false_posts_nothing_and_writes_no_history_pair(caplog):
    world = _world({"records": [], "keep": False, "title": "Weather in Lisbon", "summary": ""})
    with caplog.at_level(logging.INFO):
        await _end(world)
    assert [call[0] for call in world.extractor.calls] == ["voice"]
    assert world.channel.sent == []
    assert world.sessions.batches == []
    [line] = [r.getMessage() for r in caplog.records if "nothing worth keeping" in r.getMessage()]
    assert fingerprint(_CALL) in line and "Weather in Lisbon" in line


async def test_keep_false_never_logs_the_summary_text(caplog):
    world = _world({"records": [], "keep": False, "title": "Weather", "summary": "A text the model wrote anyway."})
    with caplog.at_level(logging.DEBUG):
        await _end(world)
    assert world.channel.sent == [] and world.sessions.batches == []
    assert not any("A text the model wrote anyway." in r.getMessage() for r in caplog.records)


async def test_keep_true_writes_the_event_and_note_pair_and_posts_nothing_to_the_chat():
    world = _world({"records": [], "keep": True, "title": "Friday reminder", "summary": _NOTE})
    await _end(world)
    assert world.extractor.calls == [("voice", _ACCOUNT, _USER, _TURNS)]
    note = f"{CALL_NOTE_PREFIX}{_NOTE}"
    assert world.channel.sent == []                       # decisions/chat_carries_conversation_only.md
    [batch] = world.sessions.batches
    assert batch["session_id"] == f"{_USER}:{_CHANNEL}" and batch["owner_id"] == _USER
    event, kept = batch["messages"]
    assert (event.role, event.parts[0].text) == ("user", call_event_from_turns(_TURNS, "UTC", call_kind="web"))
    assert (kept.role, kept.parts[0].text) == ("model", note)
    # Not the owner's words: the retelling is never handed to the consolidator as user text (the owner rejected that).
    assert event.parts[0].consolidation_text is None and kept.parts[0].consolidation_text is None


async def test_an_extraction_without_keep_leaves_no_note():
    """Only the companion summarizer answers keep; a result without it is never read as a note to post."""
    world = _world({"records": [], "title": "Budget", "summary": _NOTE})
    await _end(world)
    assert world.channel.sent == [] and world.sessions.batches == []


async def test_a_summarizer_failure_propagates_to_the_control_plane_and_posts_nothing():
    world = _world({})

    async def _fail(*args, **kwargs):
        raise RuntimeError("Extraction failed: parse_error")

    world.extractor.extract = _fail
    with pytest.raises(RuntimeError, match="parse_error"):
        await _end(world)
    assert world.channel.sent == [] and world.sessions.batches == []



async def test_a_kept_note_goes_to_the_memory_inbox_with_the_place_after_the_history_write():
    world = _world({"records": [], "keep": True, "title": "Friday reminder", "summary": _NOTE})
    await _end(world, call_place=_PLACE)
    assert world.channel.sent == [] and len(world.sessions.batches) == 1
    [item] = await _submitted(world)
    assert (item.client_id, item.client_name) == (LELIK_CALL_CLIENT.client_id, LELIK_CALL_CLIENT.client_name)
    assert item.information == f"{CALL_NOTE_SUBMISSION_HEAD}\n\n{_NOTE}\n\nWhere you called from: {_PLACE}"
    assert item.basis is Basis.SAID and item.said_when == "2026-09-22 20:07" and item.happens_when == ""
    assert item.account_id == _ACCOUNT


async def test_a_kept_note_without_a_place_goes_to_the_inbox_as_the_note_alone():
    world = _world({"records": [], "keep": True, "title": "Friday reminder", "summary": _NOTE})
    await _end(world)
    [item] = await _submitted(world)
    assert item.information == f"{CALL_NOTE_SUBMISSION_HEAD}\n\n{_NOTE}" and "called from" not in item.information


async def test_the_inbox_item_says_it_is_an_ai_summary_of_the_owners_call_before_the_note():
    """Triage reads the item with the rules of any submission, so the item itself names its source: a code-written
    head before the note, then the note, then the place."""
    world = _world({"records": [], "keep": True, "title": "Friday reminder", "summary": _NOTE})
    await _end(world, call_place=_PLACE)
    await _end(world)
    texts = {item.information for item in await _submitted(world)}
    assert CALL_NOTE_SUBMISSION_HEAD == (
        "An AI-written summary of the owner's call with Lelik, the owner's voice assistant, made right after the call "
        "and addressed to the owner as \"you\"; it may misremember or merge what was said.")
    assert texts == {f"{CALL_NOTE_SUBMISSION_HEAD}\n\n{_NOTE}\n\nWhere you called from: {_PLACE}",
                     f"{CALL_NOTE_SUBMISSION_HEAD}\n\n{_NOTE}"}


async def test_a_note_not_kept_and_a_silent_call_send_nothing_to_the_inbox():
    world = _world({"records": [], "keep": False, "title": "Weather in Lisbon", "summary": ""})
    await _end(world, call_place=_PLACE)
    await _end(world, turns=[{"request_text": "", "response_text": "Hello?"}], call_place=_PLACE)
    assert await _submitted(world) == []


@pytest.mark.parametrize("inbox", [_FailingInbox(), None])
async def test_a_failed_or_absent_inbox_never_touches_the_history_write(inbox, caplog):
    world = _world({"records": [], "keep": True, "title": "Friday reminder", "summary": _NOTE}, inbox=inbox)
    with caplog.at_level(logging.INFO):
        await _end(world, call_place=_PLACE)   # must not raise
    assert world.channel.sent == [] and len(world.sessions.batches) == 1
    lines = [r.getMessage() for r in caplog.records if fingerprint(_CALL) in r.getMessage()]
    assert any("submit failed: RuntimeError" in line or "no memory inbox" in line for line in lines)
    assert not any(_NOTE in r.getMessage() or "Oak Street" in r.getMessage() for r in caplog.records)


async def test_the_call_source_counts_against_the_inbox_caps_and_a_refusal_is_reported(caplog):
    """The call source has no exemption: past the day's per-source cap nothing more is stored, the history is still
    written, and the refusal is a WARNING, never silent."""
    from src.domain.memory_inbox import RECEIVED_PER_CLIENT_PER_DAY, SubmissionDraft
    world = _world({"records": [], "keep": True, "title": "Friday reminder", "summary": _NOTE})
    filler = [SubmissionDraft(f"call {n}", Basis.SAID, "", "") for n in range(RECEIVED_PER_CLIENT_PER_DAY)]
    await world.inbox.repo.add_submissions(_USER, _ACCOUNT, LELIK_CALL_CLIENT, filler, _NOW, "2026-09-22")
    with caplog.at_level(logging.INFO):
        await _end(world, call_place=_PLACE)
    assert len(await world.inbox.repo.received(_USER, 100)) == RECEIVED_PER_CLIENT_PER_DAY
    assert world.channel.sent == [] and len(world.sessions.batches) == 1
    assert any(r.levelno == logging.WARNING and "cap is reached" in r.getMessage() for r in caplog.records)
