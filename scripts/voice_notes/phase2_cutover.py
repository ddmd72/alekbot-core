"""Voice notes phase 2 cut-over (docs/10_rfcs/VOICE_NOTES_RFC.md §16, part 5).

    python scripts/with_secrets.py -- python scripts/voice_notes/phase2_cutover.py [--apply] [--no-seed]

Dry run by default: prints counts and writes nothing. `--apply` writes. Run it after the phase-2 code is deployed and
before the first scheduled run hands the notes. Ids and names come from the environment (`scripts/_firestore.py`,
`EnvironmentConfig`, `GCS_WORKSPACE_BUCKET`); nothing is hardcoded and no transcript text is ever printed.

What it does, each step idempotent (a second run finds nothing to do):
1. Phase-1 open items move to `pending`: every owner inbox item in a state phase 2 removed (`proposed`, `deferred`,
   `accepted`) and every `failed` item whose step no longer exists (`process`, `execute`). Each note's verbatim file is
   written first by `VoiceNoteItemType.keep_file`, the function `prepare` uses (created, never overwritten), and its path
   is stored as the payload's `file_path`; the proposal layer's fields are dropped. An `accepted` item is moved too: its
   action is not executed by this script. An item whose payload cannot be read is counted and left alone.
2. The two removed settings are deleted at every level that stores them: the SYSTEM document's entries
   (`inbox_to_cabinet_days.<type>`, `inbox_digest_max_items`) and each user's `config` map. The stale `execute_due_at` of
   the schedule documents goes too.
3. Each user with a `voice_note` schedule state that has no `skill_seeded_at` is given the default `voice-notes` skill
   (`SkillService.seed`, only when the user has none of that name) and the marker is set. The seed code ships in the
   seed branch of the phase-2 build; where the tree lacks it, the step reports `unavailable` and the first prepared note
   seeds (§10.2 step 3).
"""
import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from google.cloud import firestore  # noqa: E402
from google.cloud.firestore_v1.field_path import FieldPath  # noqa: E402

VOICE_NOTE_TYPE = "voice_note"
# States phase 2 removed, and the failed steps that went with them.
REMOVED_STATES = ("proposed", "deferred", "accepted")
REMOVED_STEPS = ("process", "execute")
LEGACY_ITEM_FIELDS = ("revision", "proposal", "proposed_at", "corrections", "decision")
REMOVED_SETTINGS = ("inbox_to_cabinet_days", "inbox_digest_max_items")

Keeper = Callable[[str, Dict[str, Any], Optional[Sequence[str]]], Awaitable[str]]
LanguagesOf = Callable[[str], Awaitable[Optional[Sequence[str]]]]
Seeder = Callable[[str, str], Awaitable[Optional[str]]]     # (user_id, account_id) -> a refusal reason, or None


class Counts:
    """What a run found or did, by name: printed as counts, never as content."""

    def __init__(self) -> None:
        self.values: Dict[str, int] = {}

    def add(self, name: str, n: int = 1) -> None:
        self.values[name] = self.values.get(name, 0) + n

    def get(self, name: str) -> int:
        return self.values.get(name, 0)


def _readable(payload: Any) -> bool:
    """What `keep_file` needs of a phase-1 payload: a note id, a recording time and a transcript."""
    return (isinstance(payload, dict) and bool(payload.get("note_id")) and bool(payload.get("recorded_at"))
            and bool(payload.get("transcript")))


def _legacy_kind(doc: Dict[str, Any]) -> Optional[str]:
    state = doc.get("state")
    if state in REMOVED_STATES:
        return str(state)
    if state == "failed" and doc.get("failed_step") in REMOVED_STEPS:
        return f"failed_{doc.get('failed_step')}"
    return None


async def _items_to_move(db: Any, items_collection: str) -> List[Tuple[str, Dict[str, Any], str]]:
    found: List[Tuple[str, Dict[str, Any], str]] = []
    query = db.collection(items_collection).where("state", "in", [*REMOVED_STATES, "failed"])
    async for snap in query.stream():
        doc = snap.to_dict() or {}
        kind = _legacy_kind(doc)
        if kind is not None:
            found.append((snap.id, doc, kind))
    return found


async def _move_item(db: Any, items_collection: str, item_id: str, expect_state: Any, expect_state_at: Any,
                     file_path: str, now: datetime) -> bool:
    """`<legacy state>` -> `pending`, written only while the item is still in the state it was read in."""
    ref = db.collection(items_collection).document(item_id)

    @firestore.async_transactional
    async def body(transaction: Any) -> bool:
        snap = await ref.get(transaction=transaction)
        stored = snap.to_dict() or {}
        if not snap.exists or stored.get("state") != expect_state or stored.get("state_at") != expect_state_at:
            return False
        payload = dict(stored.get("payload") or {})
        payload["file_path"] = file_path
        update: Dict[str, Any] = {"state": "pending", "state_at": now, "payload": payload, "attempts": 0,
                                  "error": None, "failed_step": None}
        update.update({name: firestore.DELETE_FIELD for name in LEGACY_ITEM_FIELDS if name in stored})
        transaction.update(ref, update)
        return True

    return bool(await body(db.transaction()))


async def move_items(db: Any, items_collection: str, keep: Keeper, languages_of: LanguagesOf, apply: bool,
                     now: datetime, counts: Counts) -> None:
    for item_id, doc, kind in await _items_to_move(db, items_collection):
        counts.add(f"items_{kind}")
        payload = doc.get("payload")
        if doc.get("type_id") != VOICE_NOTE_TYPE or not _readable(payload):
            counts.add("items_unreadable")
            continue
        if not apply:
            counts.add("files_to_write")
            continue
        try:
            path = await keep(str(doc["user_id"]), dict(payload), await languages_of(str(doc["user_id"])))
        except Exception as exc:
            print(f"item {item_id[:8]}: file not written ({type(exc).__name__}); item left as it is")
            counts.add("items_failed")
            continue
        counts.add("files_written")
        if await _move_item(db, items_collection, item_id, doc.get("state"), doc.get("state_at"), path, now):
            counts.add("items_moved")
        else:
            counts.add("items_changed_meanwhile")


async def drop_removed_settings(db: Any, system_collection: str, users_collection: str, apply: bool,
                                counts: Counts) -> None:
    system_ref = db.collection(system_collection).document("system")
    snap = await system_ref.get()
    entries = ((snap.to_dict() or {}).get("entries") or {}) if snap.exists else {}
    stale = [path for path in entries if path.split(".", 1)[0] in REMOVED_SETTINGS]
    counts.add("system_entries", len(stale))
    if stale and apply:
        await system_ref.update({FieldPath("entries", path).to_api_repr(): firestore.DELETE_FIELD for path in stale})
    async for user in db.collection(users_collection).stream():
        config = (user.to_dict() or {}).get("config")
        names = [n for n in REMOVED_SETTINGS if isinstance(config, dict) and n in config]
        if not names:
            continue
        counts.add("user_profiles")
        if apply:
            await user.reference.update({f"config.{n}": firestore.DELETE_FIELD for n in names})


async def clean_schedules(db: Any, schedules_collection: str, apply: bool, counts: Counts) -> None:
    async for snap in db.collection(schedules_collection).stream():
        if "execute_due_at" in (snap.to_dict() or {}):
            counts.add("schedule_execute_fields")
            if apply:
                await snap.reference.update({"execute_due_at": firestore.DELETE_FIELD})


async def _mark_seeded(db: Any, schedules_collection: str, schedule_id: str, now: datetime,
                       refusal: Optional[str]) -> bool:
    ref = db.collection(schedules_collection).document(schedule_id)

    @firestore.async_transactional
    async def body(transaction: Any) -> bool:
        snap = await ref.get(transaction=transaction)
        if not snap.exists or (snap.to_dict() or {}).get("skill_seeded_at") is not None:
            return False
        transaction.update(ref, {"skill_seeded_at": now, "skill_seed_refusal": refusal})
        return True

    return bool(await body(db.transaction()))


async def seed_skills(db: Any, schedules_collection: str, seeder: Optional[Seeder], apply: bool, now: datetime,
                      counts: Counts) -> None:
    async for snap in db.collection(schedules_collection).where("type_id", "==", VOICE_NOTE_TYPE).stream():
        doc = snap.to_dict() or {}
        if doc.get("skill_seeded_at") is not None:
            continue
        counts.add("seed_pending")
        if seeder is None or not apply:
            continue
        try:
            refusal = await seeder(str(doc["user_id"]), str(doc["account_id"]))
        except Exception as exc:
            print(f"seed of user {str(doc['user_id'])[:8]} failed ({type(exc).__name__}); retried by the next run")
            counts.add("seed_failed")
            continue
        if await _mark_seeded(db, schedules_collection, snap.id, now, refusal):
            counts.add("seed_refused" if refusal else "seeded")


async def run(db: Any, env: Any, keep: Keeper, languages_of: LanguagesOf, seeder: Optional[Seeder], apply: bool,
              emit: Callable[[str], None] = print, now: Optional[datetime] = None) -> int:
    """The whole cut-over over `db`; returns the exit code (1 when an item could not be moved)."""
    now = now or datetime.now(timezone.utc)
    counts = Counts()
    emit(f"mode: {'apply' if apply else 'dry run (nothing written; --apply writes)'}")
    await move_items(db, env.owner_inbox_collection, keep, languages_of, apply, now, counts)
    await drop_removed_settings(db, env.system_config_collection, env.domain_users_collection, apply, counts)
    await clean_schedules(db, env.owner_inbox_schedule_collection, apply, counts)
    await seed_skills(db, env.owner_inbox_schedule_collection, seeder, apply, now, counts)
    emit("items: " + " ".join(f"{k}={counts.get('items_' + k)}" for k in (
        "proposed", "deferred", "accepted", "failed_process", "failed_execute", "unreadable")))
    if apply:
        emit(f"items: moved={counts.get('items_moved')} files_written={counts.get('files_written')} "
             f"changed_meanwhile={counts.get('items_changed_meanwhile')} failed={counts.get('items_failed')}")
    else:
        emit(f"items: to_move={sum(counts.get('items_' + k) for k in ('proposed', 'deferred', 'accepted', 'failed_process', 'failed_execute')) - counts.get('items_unreadable')} "
             f"files_to_write={counts.get('files_to_write')}")
    emit(f"settings: system_entries={counts.get('system_entries')} user_profiles={counts.get('user_profiles')} "
         f"schedule_execute_fields={counts.get('schedule_execute_fields')}")
    seed_note = "" if seeder is not None else " (seeding unavailable in this tree: the first prepared note seeds)"
    emit(f"skill seed: users_without_marker={counts.get('seed_pending')} seeded={counts.get('seeded')} "
         f"refused={counts.get('seed_refused')} failed={counts.get('seed_failed')}{seed_note}")
    return 1 if counts.get("items_failed") or counts.get("seed_failed") else 0


# ------------------------------------------------------------------------------------------------ the real wiring

def _build_live(db: Any, env: Any, seed: bool) -> Tuple[Keeper, LanguagesOf, Optional[Seeder]]:
    """The workspace, the voice type's `keep_file` and, when the tree has the seed code, the skill seeder."""
    from src.adapters.gcs_workspace_adapter import GcsWorkspaceAdapter
    from src.services.voice_note_item_type import VoiceNoteItemType
    from src.services.workspace_service import WorkspaceService

    bucket = os.getenv("GCS_WORKSPACE_BUCKET", "")
    if not bucket:
        raise SystemExit("GCS_WORKSPACE_BUCKET is not set: the notes' files cannot be written")
    files = WorkspaceService(store=GcsWorkspaceAdapter(bucket))
    # `keep_file` touches only the workspace service: the other collaborators are not used by this script.
    voice_type = VoiceNoteItemType(opener=None, media=None, transcriber=None, files=files, wake=None,  # type: ignore[arg-type]
                                   voice_languages=lambda _user: None)  # type: ignore[arg-type,return-value]

    async def languages_of(user_id: str) -> Optional[Sequence[str]]:
        snap = await db.collection(env.domain_users_collection).document(user_id).get()
        config = (snap.to_dict() or {}).get("config") if snap.exists else None
        languages = config.get("voice_languages") if isinstance(config, dict) else None
        return list(languages) if isinstance(languages, list) and languages else None

    return voice_type.keep_file, languages_of, (_live_seeder(db, env) if seed else None)


def _live_seeder(db: Any, env: Any) -> Optional[Seeder]:
    try:
        from src.domain.voice_note_skill_texts import default_voice_note_skill
        from src.services.skill_service import SkillService
        if not hasattr(SkillService, "seed"):
            return None
    except ImportError:
        return None
    from src.adapters.firestore_skill_repository import FirestoreSkillRepository
    from src.adapters.security.regex_adapter import RegexSecurityAdapter
    from src.adapters.security.composite_adapter import CompositeAdapter
    skills = SkillService(repository=FirestoreSkillRepository(db, env),
                          security_port=CompositeAdapter(adapters=[RegexSecurityAdapter()], strategy="worst_case"))

    async def seeder(user_id: str, account_id: str) -> Optional[str]:
        from src.domain.skill import SkillSeedOutcome
        result = await skills.seed(user_id, account_id, default_voice_note_skill())
        return result.reason if result.outcome is SkillSeedOutcome.REFUSED else None

    return seeder


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true", help="write (the default is a dry run)")
    parser.add_argument("--no-seed", action="store_true", help="leave the skill seed to the first prepared note")
    args = parser.parse_args()

    from scripts._firestore import async_client
    from src.config.environment import EnvironmentConfig

    env = EnvironmentConfig()
    db = async_client()
    keep, languages_of, seeder = _build_live(db, env, seed=not args.no_seed)
    sys.exit(asyncio.run(run(db, env, keep, languages_of, seeder, args.apply)))


if __name__ == "__main__":
    main()
