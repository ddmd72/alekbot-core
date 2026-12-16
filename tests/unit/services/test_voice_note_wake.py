"""The voice-notes wake-up (VOICE_NOTES_RFC §10.4, §10.6): the voice-note type's `hand` over the real `VoiceNoteWake` and
the production services between it and Smart (`SeamWorld`: the real `UserNotificationService`, coordinator and session
store; Smart a scripted stand-in). Assertions are on what Smart received, what was posted and what the session stores.

The note texts come from the invented universe: "Call dad about Christmas lunch at Maria's" and the "Dry garden shed"
project's "roofing felt (10 m²) priced and ordered"."""
from datetime import datetime, timedelta, timezone
from typing import List

import pytest

from src.domain.owner_inbox import RUN_LOCK_FOR, InboxRunContext, OwnerInboxItem, received_item
from src.domain.owner_inbox_policy import InboxInvariants, InboxTypePolicy, Provenance
from src.domain.turn_event import TurnEvent
from src.domain.user import UserBotConfig, UserProfile
from src.domain.voice_note import VOICE_NOTE_POLICY, VOICE_NOTE_SKILL_NAME
from src.domain.voice_note_wake_texts import alert_frame, event_header, history_line
from src.infrastructure.notification_sla import dispatch_deadline_s
from src.services.owner_inbox_service import TASK_DEADLINE_S
from src.services.voice_note_item_type import VoiceNoteItemType
from src.services.voice_note_wake import WAKE_KIND, VoiceNoteWake
from src.services.workspace_service import WorkspaceService
from tests.support.seam_world import ACCOUNT, PRIMARY, USER, SeamWorld, fails, require, says
from tests.support.task_file_fakes import InMemoryMediaStorage
from tests.support.voice_note_sealer import FakeNoteOpener
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

NOW = datetime(2026, 12, 15, 7, 30, tzinfo=timezone.utc)
CALL_DAD = "Call dad about Christmas lunch at Maria's"
ROOFING = "roofing felt (10 m²) priced and ordered"
SESSION = f"{USER}:{PRIMARY[1]}"
ANSWER = "Two notes are waiting: a call to your dad and the shed's roofing felt. Shall I set a reminder for the call?"


class Rig:
    """The voice-note type with its real wake-up on a seam world. `skill` answers whether the owner has his skill."""

    def __init__(self, world: SeamWorld, skill: bool = True) -> None:
        self.world = world
        self.workspace = InMemoryWorkspaceStore()
        self.skill = skill

        async def skill_present(user_id: str) -> bool:
            return self.skill

        async def languages(user_id: str):
            return ["en"]

        self.wake = VoiceNoteWake(policy=VOICE_NOTE_POLICY, users=world.users, notifications=world.notifier,
                                  ensure_agents=world.factory.ensure_agents_for_user, skill_present=skill_present)
        self.type = VoiceNoteItemType(opener=FakeNoteOpener(), media=InMemoryMediaStorage(), transcriber=None,  # type: ignore[arg-type]
                                      files=WorkspaceService(self.workspace), wake=self.wake,
                                      voice_languages=languages)

    async def note(self, source: str, transcript: str, recorded: str) -> OwnerInboxItem:
        payload = {"note_id": source, "blob_key": f"owner-inbox/{source}.vnote", "body_sha256": "ab",
                   "key_version": "1", "recorded_at": recorded, "utc_offset_min": 60, "transcript": transcript,
                   "cut_short": False, "duration_s": 4.0}
        payload["file_path"] = await self.type.keep_file(USER, payload, ["en"])
        return received_item(user_id=USER, account_id=ACCOUNT, type_id="voice_note", source_id=source,
                             body_hash="ab", payload=payload, occurred_at=datetime.fromisoformat(recorded), now=NOW)

    async def hand(self, items: List[OwnerInboxItem]):
        return await self.type.hand(items, InboxRunContext(USER, ACCOUNT, "Europe/Lisbon", NOW))


async def _two_notes(rig: Rig):
    later = await rig.note("n2", ROOFING, "2026-12-14T18:10:00+00:00")
    earlier = await rig.note("n1", CALL_DAD, "2026-12-14T09:05:00+00:00")
    return earlier, later


async def test_the_wake_up_hands_the_paths_to_smart_and_history_keeps_only_the_count(monkeypatch):
    world = SeamWorld(monkeypatch)
    await world.set_primary(*PRIMARY)
    smart = world.agent("smart_response_agent").play(says(ANSWER))
    rig = Rig(world)
    earlier, later = await _two_notes(rig)

    outcome = await rig.hand([later, earlier])

    require(not world.unscripted(), "Smart was scripted for the one wake-up turn")
    [message] = smart.received
    paths = (earlier.payload["file_path"], later.payload["file_path"])             # oldest first by recording time
    assert TurnEvent.from_context(message.context) == TurnEvent(event_header(True), paths)
    assert [p.text for p in message.context["current_message_parts"]] == [f"[System: {alert_frame(2)}]"]
    assert message.context["run_origin"] == "background:voice_notes_wake"
    fire_key = message.context["run_fire_key"]
    assert outcome.started and outcome.refs == {earlier.item_id: f"wake:{fire_key}", later.item_id: f"wake:{fire_key}"}
    assert world.factory.ensured == [USER]
    assert [p.value for p in world.posts_to(*PRIMARY)] == [ANSWER]
    stored = world.history(SESSION)
    assert stored == [("user", history_line(2), history_line(2)), ("model", ANSWER, ANSWER)]
    for text in (CALL_DAD, ROOFING, *paths):
        assert all(text not in (t or "") and text not in (f or "") for _, t, f in stored)
        assert all(text not in p.text for p in message.context["current_message_parts"])


async def test_without_the_skill_the_header_names_no_skill_and_with_it_points_at_use_skill(monkeypatch):
    world = SeamWorld(monkeypatch)
    await world.set_primary(*PRIMARY)
    smart = world.agent("smart_response_agent").play(says("A new voice note has arrived. How shall I handle it?"))
    rig = Rig(world, skill=False)
    earlier, _ = await _two_notes(rig)

    await rig.hand([earlier])

    require(not world.unscripted(), "Smart was scripted for the one wake-up turn")
    event = TurnEvent.from_context(smart.received[0].context)
    assert event.header == event_header(False) and VOICE_NOTE_SKILL_NAME not in event.header
    assert VOICE_NOTE_SKILL_NAME in event_header(True) and "use_skill" in event_header(True)


async def test_a_turn_that_started_and_failed_still_hands_the_notes(monkeypatch):
    world = SeamWorld(monkeypatch)
    await world.set_primary(*PRIMARY)
    world.agent("smart_response_agent").play(fails())
    rig = Rig(world)
    earlier, _ = await _two_notes(rig)

    outcome = await rig.hand([earlier])

    require(not world.unscripted(), "Smart was scripted for the one wake-up turn")
    assert outcome.started and list(outcome.refs) == [earlier.item_id]


async def test_with_no_channel_the_turn_never_starts_and_nothing_is_handed(monkeypatch):
    world = SeamWorld(monkeypatch)
    smart = world.agent("smart_response_agent")
    rig = Rig(world)
    earlier, _ = await _two_notes(rig)

    outcome = await rig.hand([earlier])

    assert not outcome.started and outcome.refs == {} and smart.received == []
    assert world.history(SESSION) == []


@pytest.mark.parametrize("profile", [
    None,
    UserProfile(user_id=USER, account_id=ACCOUNT, is_active=False, config=UserBotConfig(timezone="Europe/Berlin")),
])
async def test_an_absent_or_inactive_owner_is_refused_and_nothing_runs(monkeypatch, profile):
    world = SeamWorld(monkeypatch)
    await world.set_primary(*PRIMARY)
    smart = world.agent("smart_response_agent")
    rig = Rig(world)
    earlier, _ = await _two_notes(rig)
    if profile is None:
        world.users._profiles.pop(USER)
    else:
        world.users.put(profile)

    outcome = await rig.hand([earlier])

    assert not outcome.started and smart.received == [] and world.factory.ensured == []
    assert world.posts_to(*PRIMARY) == [] and world.history(SESSION) == []


async def test_a_note_prepared_before_its_file_existed_gets_its_file_before_the_hand_over(monkeypatch):
    world = SeamWorld(monkeypatch)
    await world.set_primary(*PRIMARY)
    smart = world.agent("smart_response_agent").play(says(ANSWER))
    rig = Rig(world)
    earlier, _ = await _two_notes(rig)
    path = earlier.payload["file_path"]
    rig.workspace.objects.clear()
    phase_one = earlier.model_copy(update={"payload": {k: v for k, v in earlier.payload.items() if k != "file_path"}})

    await rig.hand([phase_one])

    require(not world.unscripted(), "Smart was scripted for the one wake-up turn")
    assert TurnEvent.from_context(smart.received[0].context).lines == (path,)
    assert rig.workspace.live_text(USER, path).endswith(CALL_DAD)


# ------------------------------------------------------------------------------------------------ guards and deadlines

def test_only_a_type_of_the_owners_own_words_may_wake_the_bot():
    outside = InboxTypePolicy(settings=VOICE_NOTE_POLICY.settings,
                              invariants=InboxInvariants(provenance=Provenance.OUTSIDE, wakes_bot=True))
    with pytest.raises(ValueError, match="own words"):
        VoiceNoteWake(policy=outside, users=None, notifications=None, ensure_agents=None,  # type: ignore[arg-type]
                      skill_present=None)  # type: ignore[arg-type]


async def test_a_wake_up_without_a_note_is_refused(monkeypatch):
    rig = Rig(SeamWorld(monkeypatch))
    with pytest.raises(ValueError):
        await rig.wake.wake(USER, [])


def test_the_wake_up_turn_runs_inside_the_run_task_and_its_lock():
    # The turn is started inside the `owner_inbox_process` run (§18): the run task's deadline must hold the wake-up
    # kind's whole budget, and the run lock must outlive the task, or a second run could hand the same notes.
    assert TASK_DEADLINE_S >= dispatch_deadline_s(WAKE_KIND)
    assert RUN_LOCK_FOR >= timedelta(seconds=TASK_DEADLINE_S)
