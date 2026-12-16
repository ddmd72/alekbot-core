"""The voice-note type's skill seed (VOICE_NOTES_RFC §10.2 step 3, §10.5): the real `SkillService` over an evaluating
database, the real inbox store (`owner_inbox_store`) holding the marker, and the real type's `prepare` over the reference
sealer. Assertions are on the stored skill, the stored schedule document and what the wake-up's presence check answers.

Invented cast only: `usr-1` Alex (`acc-1`) and `usr-2` Clara (`acc-2`)."""
import asyncio
import logging
from datetime import datetime, timezone
from typing import List, Optional

import pytest

from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.adapters.firestore_skill_repository import FirestoreSkillRepository
from src.adapters.security.composite_adapter import CompositeAdapter
from src.adapters.security.regex_adapter import RegexSecurityAdapter
from src.composition.owner_inbox_types import voice_notes_skill_present
from src.config.environment import EnvironmentConfig
from src.domain.owner_inbox import OwnerInboxItem, received_item
from src.domain.skill import MAX_CUSTOM_SKILLS_PER_USER, Skill
from src.domain.voice_note import VOICE_NOTE_SKILL_NAME, VOICE_NOTE_TYPE_ID
from src.domain.voice_note_skill_texts import default_voice_note_skill
from src.domain.voice_note_wake_texts import event_header
from src.ports.audio_transcription_port import AudioTranscriptionPort
from src.services.owner_inbox_skill_seed import OwnerInboxSkillSeed
from src.services.skill_service import SkillService
from src.services.voice_note_item_type import VoiceNoteItemType
from src.services.workspace_service import WorkspaceService
from tests.support.firestore_eval import EvalDb
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.task_file_fakes import InMemoryMediaStorage
from tests.support.voice_note_sealer import FakeNoteOpener, seal
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
PCM = bytes(32000 * 2)
ALEX, ALEX_ACC = "usr-1", "acc-1"
CLARA, CLARA_ACC = "usr-2", "acc-2"


def _text(skill: Optional[Skill]):
    return None if skill is None else (skill.name, skill.description, skill.body)


class Transcriber(AudioTranscriptionPort):
    async def transcribe(self, local_path: str, mime_type: str, languages=None) -> str:
        return "Roofing felt priced and ordered"

    async def transcribe_metered(self, local_path, mime_type, languages=None):
        raise AssertionError("the type bills nothing")


class World:
    def __init__(self) -> None:
        self.store = owner_inbox_store()
        self.skills = SkillService(
            FirestoreSkillRepository(EvalDb(), EnvironmentConfig()),
            CompositeAdapter(adapters=[RegexSecurityAdapter()], strategy="worst_case"),
            system_skills=load_system_skills(SYSTEM_SKILLS_ROOT))
        self.media = InMemoryMediaStorage()
        self.clock_calls = 0

        async def languages(user_id: str):
            return ["en"]

        self.type = VoiceNoteItemType(
            opener=FakeNoteOpener(), media=self.media, transcriber=Transcriber(),
            files=WorkspaceService(InMemoryWorkspaceStore()), wake=None, voice_languages=languages,  # type: ignore[arg-type]
            seed=OwnerInboxSkillSeed(skills=self.skills, schedules=self.store.repo, clock=self._clock))

    def _clock(self) -> datetime:
        self.clock_calls += 1
        return NOW

    async def prepare(self, source: str, user: str = ALEX, account: str = ALEX_ACC, schedule: bool = True) -> None:
        key = f"owner-inbox/{user}/voice_note/{source}.vnote"
        await self.media.store(seal(PCM), key, "application/octet-stream")
        if schedule:
            await self.store.repo.ensure_schedule(user, account, VOICE_NOTE_TYPE_ID, NOW)
        item: OwnerInboxItem = received_item(
            user_id=user, account_id=account, type_id=VOICE_NOTE_TYPE_ID, source_id=source, body_hash="ab",
            payload={"note_id": source, "blob_key": key, "body_sha256": "ab", "key_version": "1",
                     "recorded_at": "2026-12-14T09:05:00+00:00", "utc_offset_min": 60},
            occurred_at=NOW, now=NOW)
        await self.type.prepare(item)

    async def current(self, user: str = ALEX) -> Optional[Skill]:
        return await self.skills._repo.get_current(user, VOICE_NOTE_SKILL_NAME)

    async def marker(self, user: str = ALEX):
        return await self.store.repo.schedule(user, VOICE_NOTE_TYPE_ID)


@pytest.fixture
def world() -> World:
    return World()


async def test_the_first_prepare_seeds_the_skill_and_sets_the_marker(world):
    await world.prepare("n1")

    assert _text(await world.current()) == _text(default_voice_note_skill())
    state = await world.marker()
    assert state.skill_seeded_at == NOW and state.skill_seed_refusal is None


async def test_a_second_prepare_does_not_seed_again(world):
    await world.prepare("n1")
    first = await world.skills._repo.list_current(ALEX)
    await world.prepare("n2")

    assert world.clock_calls == 1                      # the marker was read as set: no second seed, no second write
    assert await world.skills._repo.list_current(ALEX) == first


async def test_the_marker_stops_a_re_seed_after_the_owner_deleted_the_skill(world):
    await world.prepare("n1")
    assert await world.skills.delete(ALEX, VOICE_NOTE_SKILL_NAME)

    await world.prepare("n2")

    assert await world.current() is None
    assert (await world.marker()).skill_seeded_at == NOW


async def test_an_existing_skill_of_the_owner_is_kept_and_the_user_is_marked(world):
    mine = Skill(name=VOICE_NOTE_SKILL_NAME, description="Use when Alex's voice notes are waiting.",
                 body="1. Go through the notes with me first.")
    await world.skills.save(ALEX, ALEX_ACC, mine)

    await world.prepare("n1")

    assert _text(await world.current()) == _text(mine)
    assert (await world.marker()).skill_seeded_at == NOW


async def test_a_refused_seed_is_recorded_and_the_prepare_still_succeeds(world, caplog):
    for index in range(MAX_CUSTOM_SKILLS_PER_USER):
        await world.skills.save(ALEX, ALEX_ACC, Skill(name=f"skill-{index}", description="Use when x.", body="1. Open."))

    with caplog.at_level(logging.ERROR):
        await world.prepare("n1")

    state = await world.marker()
    assert state.skill_seeded_at == NOW and "SkillCapExceeded" in (state.skill_seed_refusal or "")
    assert await world.current() is None
    assert await voice_notes_skill_present(world.skills)(ALEX) is False


async def test_a_backend_failure_of_the_seed_leaves_the_marker_unset_and_the_next_note_retries(world, monkeypatch, caplog):
    real = world.skills.seed
    calls: List[str] = []

    async def failing(*args, **kwargs):
        calls.append("failed")
        raise RuntimeError("firestore unavailable")

    monkeypatch.setattr(world.skills, "seed", failing)
    with caplog.at_level(logging.ERROR):
        await world.prepare("n1")                       # does not raise
    assert calls == ["failed"] and (await world.marker()).skill_seeded_at is None
    assert any("skill seed failed" in r.getMessage() for r in caplog.records)

    monkeypatch.setattr(world.skills, "seed", real)
    await world.prepare("n2")

    assert _text(await world.current()) == _text(default_voice_note_skill())
    assert (await world.marker()).skill_seeded_at == NOW


async def test_the_marker_is_written_once_when_first_prepares_run_together(world):
    await asyncio.gather(world.prepare("n1"), world.prepare("n2"), world.prepare("n3"))

    state = await world.marker()
    assert state.skill_seeded_at == NOW and state.skill_seed_refusal is None
    assert await world.current() is not None
    assert world.clock_calls >= 1


async def test_the_marker_write_is_a_precondition_write(world):
    await world.store.repo.ensure_schedule(ALEX, ALEX_ACC, VOICE_NOTE_TYPE_ID, NOW)

    assert await world.store.repo.mark_skill_seeded(ALEX, VOICE_NOTE_TYPE_ID, NOW, "first") is True
    assert await world.store.repo.mark_skill_seeded(ALEX, VOICE_NOTE_TYPE_ID, NOW.replace(hour=12), None) is False
    assert await world.store.repo.mark_skill_seeded(CLARA, VOICE_NOTE_TYPE_ID, NOW) is False     # no schedule state

    state = await world.marker()
    assert state.skill_seeded_at == NOW and state.skill_seed_refusal == "first"


async def test_each_user_is_seeded_on_their_own_marker(world):
    await world.prepare("n1")
    await world.prepare("n2", user=CLARA, account=CLARA_ACC)

    assert await world.current(ALEX) is not None and await world.current(CLARA) is not None
    assert (await world.marker(CLARA)).skill_seeded_at == NOW


async def test_the_wake_up_header_follows_whether_the_skill_exists(world):
    present = voice_notes_skill_present(world.skills)
    assert await present(ALEX) is False

    await world.prepare("n1")
    assert await present(ALEX) is True
    with_skill = event_header(await present(ALEX))
    assert VOICE_NOTE_SKILL_NAME in with_skill

    await world.skills.delete(ALEX, VOICE_NOTE_SKILL_NAME)
    without = event_header(await present(ALEX))
    assert VOICE_NOTE_SKILL_NAME not in without and without != with_skill
