"""The voice notes phase-2 cut-over script, on the evaluating Firestore fake and the in-memory workspace. Invented
universe only (Alex, usr-1 / acc-1)."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from scripts.voice_notes.phase2_cutover import run
from src.services.voice_note_item_type import VoiceNoteItemType
from src.services.workspace_service import WorkspaceService
from tests.support.firestore_eval import EvalDb, eval_transactions
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER, ACC, TYPE = "usr-1", "acc-1", "voice_note"
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
ENV = SimpleNamespace(owner_inbox_collection="eval_owner_inbox", owner_inbox_schedule_collection="eval_owner_inbox_sched",
                      system_config_collection="eval_system_config", domain_users_collection="eval_users")
TRANSCRIPT = "Call Peter about the Coimbra weekend"


def note(item_id: str, state: str, **extra) -> dict:
    payload = {"note_id": f"{item_id}bcdef12-aaaa-bbbb-cccc-dddd", "recorded_at": "2026-12-12T18:30:00+00:00",
               "utc_offset_min": 60, "transcript": TRANSCRIPT, "duration_s": 4.2, "cut_short": False, "blob_key": "k"}
    base = {"user_id": USER, "account_id": ACC, "type_id": TYPE, "source_id": item_id, "body_hash": "h", "state": state,
            "state_at": NOW, "received_at": NOW, "occurred_at": NOW, "payload": payload, "attempts": 0,
            "revision": 2, "proposal": {"action": "keep"}, "proposed_at": NOW, "corrections": [], "decision": None,
            "purge_after": None, "failed_step": None, "error": None, "effect_ref": None}
    return {**base, **extra}


@pytest.fixture
def world():
    with eval_transactions():
        db = EvalDb()
        store = InMemoryWorkspaceStore()
        keeper = VoiceNoteItemType(opener=None, media=None, transcriber=None, files=WorkspaceService(store),  # type: ignore[arg-type]
                                   wake=None, voice_languages=lambda _u: None)  # type: ignore[arg-type]
        items = db.collection(ENV.owner_inbox_collection).docs
        items["a"] = note("a", "proposed")
        items["b"] = note("b", "deferred")
        items["c"] = note("c", "accepted")
        items["d"] = note("d", "failed", failed_step="execute", attempts=3)
        items["e"] = note("e", "pending")
        items["f"] = note("f", "done", purge_after=NOW)
        items["g"] = note("g", "proposed", payload={"note_id": "x"})           # unreadable: left alone
        db.collection(ENV.owner_inbox_schedule_collection).docs[f"{USER}:{TYPE}"] = {
            "user_id": USER, "account_id": ACC, "type_id": TYPE, "created_at": NOW, "execute_due_at": NOW}
        db.collection(ENV.system_config_collection).docs["system"] = {"entries": {
            f"inbox_to_cabinet_days.{TYPE}": {"value": 3, "set_over": 7}, "inbox_digest_max_items": {"value": 5, "set_over": 10},
            f"inbox_schedule.{TYPE}": {"value": "daily", "set_over": "daily"}}}
        db.collection(ENV.domain_users_collection).docs[USER] = {"config": {
            "inbox_to_cabinet_days": {TYPE: 2}, "inbox_digest_max_items": 4, "inbox_quiet_hours": "23:00-08:00"}}
        yield SimpleNamespace(db=db, store=store, keep=keeper.keep_file, items=items)


async def languages(_user):
    return None


async def go(w, apply=False, seeder=None):
    lines = []
    code = await run(w.db, ENV, w.keep, languages, seeder, apply, lines.append, NOW)
    return code, "\n".join(lines)


async def test_the_dry_run_counts_and_writes_nothing(world):
    before = repr(world.db.collection(ENV.owner_inbox_collection).docs)
    settings = repr(world.db.collection(ENV.system_config_collection).docs)
    code, out = await go(world)
    assert code == 0 and "dry run" in out
    assert "proposed=2 deferred=1 accepted=1 failed_process=0 failed_execute=1 unreadable=1" in out
    assert "to_move=4 files_to_write=4" in out
    assert "system_entries=2 user_profiles=1 schedule_execute_fields=1" in out
    assert world.store.objects == {} and repr(world.db.collection(ENV.owner_inbox_collection).docs) == before
    assert repr(world.db.collection(ENV.system_config_collection).docs) == settings
    assert TRANSCRIPT not in out


async def test_apply_moves_open_items_to_pending_with_their_files_and_drops_the_old_settings(world):
    code, out = await go(world, apply=True)
    assert code == 0 and "moved=4 files_written=4" in out
    for key in "abcd":
        doc = world.items[key]
        assert doc["state"] == "pending" and doc["failed_step"] is None and doc["attempts"] == 0
        assert not {"revision", "proposal", "proposed_at", "corrections", "decision"} & set(doc)
        path = doc["payload"]["file_path"]
        assert path.startswith("references/voice-notes/2026-12/2026-12-12-1930-")
        assert TRANSCRIPT.encode() in world.store.objects[(USER, path)][-1][1]
    assert world.items["e"]["state"] == "pending" and "file_path" not in world.items["e"]["payload"]
    assert world.items["f"]["state"] == "done" and world.items["g"]["state"] == "proposed"
    entries = world.db.collection(ENV.system_config_collection).docs["system"]["entries"]
    assert list(entries) == [f"inbox_schedule.{TYPE}"]
    assert world.db.collection(ENV.domain_users_collection).docs[USER]["config"] == {"inbox_quiet_hours": "23:00-08:00"}
    assert "execute_due_at" not in world.db.collection(ENV.owner_inbox_schedule_collection).docs[f"{USER}:{TYPE}"]


async def test_a_second_run_finds_nothing_to_do(world):
    await go(world, apply=True)
    files = dict(world.store.objects)
    code, out = await go(world, apply=True)
    assert code == 0 and "moved=0 files_written=0" in out and "unreadable=1" in out
    assert "system_entries=0 user_profiles=0 schedule_execute_fields=0" in out
    assert world.store.objects == files


async def test_each_user_without_the_marker_is_seeded_once_and_a_refusal_is_recorded(world):
    seeded = []

    async def seeder(user_id, account_id):
        seeded.append((user_id, account_id))
        return "SkillCapExceeded: too many"

    code, out = await go(world, apply=True, seeder=seeder)
    assert code == 0 and seeded == [(USER, ACC)] and "seeded=0 refused=1" in out
    sched = world.db.collection(ENV.owner_inbox_schedule_collection).docs[f"{USER}:{TYPE}"]
    assert sched["skill_seeded_at"] == NOW and sched["skill_seed_refusal"] == "SkillCapExceeded: too many"
    await go(world, apply=True, seeder=seeder)
    assert len(seeded) == 1


async def test_without_a_seeder_the_marker_stays_unset_and_the_report_says_so(world):
    code, out = await go(world, apply=True)
    assert "seeding unavailable" in out
    assert "skill_seeded_at" not in world.db.collection(ENV.owner_inbox_schedule_collection).docs[f"{USER}:{TYPE}"]
