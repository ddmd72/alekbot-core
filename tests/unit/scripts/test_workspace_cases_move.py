"""The `cases/` move script (design `workspace_cases_root` M1-M5, M7, amendments F1, F2, F9, F10), on the in-memory
workspace store and the real reminder, skill and inbox adapters over the evaluating Firestore fake. Assertions are on
what the store and the records hold afterwards.

Invented universe only: Alex (`usr-1` / `acc-1`), the projects garden-shed and kitchen-garden, the bot's own case
coimbra-weekend."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from scripts.migration.workspace_cases_move import (
    EXIT_HARD,
    EXIT_OK,
    EXIT_SKIPPED,
    Deps,
    InboxFileRefs,
    manifest_path,
    run,
)
from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from src.adapters.firestore_project_inbox import FirestoreProjectInbox
from src.adapters.firestore_skill_repository import FirestoreSkillRepository
from src.config.environment import EnvironmentConfig
from src.domain.agent_note import NoteCreate, NoteUpdate
from src.domain.skill import Skill, SkillFile, sha256_text
from src.domain.workspace import MOVE_BACK_ORIGIN, MOVE_FIRE, MOVE_ORIGIN, MOVE_REFS_FIRE, WorkspaceDeleteMeta
from tests.support.firestore_eval import EvalDb
from tests.support.project_inbox_items import inbox_item
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER, ACC = "usr-1", "acc-1"
NOW = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
DUE = datetime.now(timezone.utc) + timedelta(days=3)
WEEKEND = "projects/coimbra-weekend.md"


class Projects:
    def __init__(self, *slugs: str) -> None:
        self.slugs = slugs

    async def list_projects(self, user_id):
        return [SimpleNamespace(slug=s) for s in self.slugs]


class World:
    def __init__(self, out_dir, *slugs: str) -> None:
        self.db = EvalDb()
        self.env = EnvironmentConfig()
        self.store = InMemoryWorkspaceStore()
        self.notes = FirestoreAgentNoteAdapter(self.db, self.env)
        self.skills = FirestoreSkillRepository(self.db, self.env)
        self.inbox = FirestoreProjectInbox(self.db, self.env.projects_collection)
        self.out_dir = out_dir
        self.lines = []
        self.deps = Deps(store=self.store, projects=Projects(*(slugs or ("garden-shed", "kitchen-garden"))),
                         notes=self.notes, skills=self.skills, inbox=self.inbox,
                         inbox_refs=InboxFileRefs(self.db, self.env.projects_collection), now=lambda: NOW)

    async def run(self, mode="apply", reverse=None):
        return await run(self.deps, [(USER, ACC)], mode, self.out_dir, emit=self.lines.append,
                         reverse_manifest=reverse)

    def text(self, path):
        return self.store.live_text(USER, path)

    def live(self, path):
        return next((v for v in self.store.versions_of(USER, path) if v.live), None)

    def writes(self):
        return [c for c in self.store.calls if c[0] in ("put", "delete")]

    def manifest(self):
        return json.loads(manifest_path(self.out_dir, USER).read_text())

    def report(self, mode):
        [path] = sorted(self.out_dir.glob(f"report-*-{mode}-*.json"))
        return json.loads(path.read_text())

    async def note(self, text, instruction, workspace_file=None, project_slug=None):
        note = await self.notes.create_note(NoteCreate(user_id=USER, text=text, instruction=instruction, due=DUE,
                                                       workspace_file=workspace_file, project_slug=project_slug))
        return note.note_id

    async def skill(self, name, body, files):
        manifest = [SkillFile(path=p, sha256=sha256_text(c), size=len(c.encode())) for p, c in files.items()]
        skill = Skill(name=name, description="Keeps the trip plan", body=body, files=manifest)
        await self.skills.create_draft(USER, f"seed{name[:4]}", skill,
                                       staged={sha256_text(c): c for c in files.values()})
        await self.skills.save_version(USER, ACC, skill, cap=20, draft_code=f"seed{name[:4]}")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# ------------------------------------------------------------------------------------------------ M1 preflight

async def test_a_clash_aborts_before_anything_is_written(world):
    world.store.seed(USER, "projects/cases/coimbra-weekend.md", "plan A")
    world.store.seed(USER, WEEKEND, "plan B")
    assert await world.run() == EXIT_HARD
    assert world.writes() == []
    assert any("all map to cases/coimbra-weekend.md" in line for line in world.lines)


async def test_a_project_named_cases_aborts(tmp_path):
    world = World(tmp_path, "garden-shed", "cases")
    world.store.seed(USER, WEEKEND, "plan")
    assert await world.run() == EXIT_HARD
    assert world.writes() == []
    assert world.text(WEEKEND) == "plan"


async def test_the_dry_run_writes_nothing_and_reports_the_lists(world):
    world.store.seed(USER, WEEKEND, "Trip plan")
    world.store.seed(USER, "projects/garden-shed/notes.md", "See workspace:projects/coimbra-weekend.md")
    world.store.seed(USER, "projects/trip-ideas/files/map.png", b"\x89PNG")
    world.store.seed(USER, "projects/trip-ideas/porto.md", "Porto")
    world.store.seed(USER, "projects/shed-check.md", "check the felt")
    await world.note("Check felt", "Look at the shed", workspace_file="projects/garden-shed/felt.md")
    await world.note("Shed weekly", "Read workspace:projects/trip-ideas/porto.md", project_slug="garden-shed",
                     workspace_file="projects/shed-check.md")
    await world.inbox.put(inbox_item(user_id=USER, file_ref=f"workspace:{WEEKEND}"))

    assert await world.run("dry-run") == EXIT_OK
    assert world.writes() == []
    report = world.report("dry-run")
    counts = report["e_counts"]
    assert (counts["sources"], counts["binaries"], counts["f9_into_project"]) == (4, 1, 1)
    assert [r["workspace_file"] for r in report["a_reminders_on_project_files"]] == ["projects/garden-shed/felt.md"]
    [outside] = report["b_project_reminders_outside_folder"]
    assert outside["workspace_file_after_move"] == "projects/garden-shed/shed-check.md"       # F9: inside its folder
    assert outside["workspace_refs_outside"] == ["cases/trip-ideas/porto.md"]
    assert report["c_project_file_links"]["total"] == 1
    assert report["d_inbox_items_outside_target"][0]["copy_to"].startswith("projects/garden-shed/inbox/")


# ------------------------------------------------------------------------------------------------ M3 moves

async def test_apply_moves_every_class_and_leaves_the_moved_note(world):
    world.store.seed(USER, WEEKEND, "Plan. Tickets: workspace:projects/coimbra-weekend/files/tickets.pdf",
                     origin="chat")
    world.store.seed(USER, "projects/coimbra-weekend/files/tickets.pdf", b"%PDF", origin="chat")
    world.store.seed(USER, "projects/cases/household-budget.md", "budget", origin="reminder", read_only=True)
    world.store.seed(USER, "projects/shed-check.md", "check the felt")
    world.store.seed(USER, "projects/garden-shed/state.md", "shed state", origin="background:fold")
    await world.note("Shed check", "Run workspace:projects/shed-check.md", project_slug="garden-shed")

    assert await world.run() == EXIT_OK

    moved = world.live("cases/coimbra-weekend.md")
    assert world.text("cases/coimbra-weekend.md") == "Plan. Tickets: workspace:binary_files/coimbra-weekend/tickets.pdf"
    assert (moved.origin, moved.fire) == ("chat", MOVE_REFS_FIRE)          # M4 rewrote its link after the move
    assert world.store.live_text(USER, "binary_files/coimbra-weekend/tickets.pdf") == "%PDF"
    assert world.live("binary_files/coimbra-weekend/tickets.pdf").fire == MOVE_FIRE
    ledger = world.live("cases/household-budget.md")
    assert (ledger.origin, ledger.read_only, ledger.fire) == ("reminder", True, MOVE_FIRE)
    assert world.text("projects/garden-shed/shed-check.md") == "check the felt"       # F9
    assert world.text("projects/garden-shed/state.md") == "shed state"
    old = world.store.versions_of(USER, WEEKEND)[-1]
    assert (old.live, old.deleted_by, old.renamed_to) == (False, MOVE_ORIGIN, "cases/coimbra-weekend.md")
    assert [e.path for e in await world.store.list(USER, "projects/") if e.live] == ["projects/garden-shed/shed-check.md",
                                                                                     "projects/garden-shed/state.md"]


async def test_apply_skips_a_destination_the_bot_wrote_after_deploy(world):
    world.store.seed(USER, WEEKEND, "old plan")
    world.store.seed(USER, "projects/trip-ideas/porto.md", "Porto")
    world.store.seed(USER, "cases/coimbra-weekend.md", "new plan", origin="chat")

    assert await world.run() == EXIT_SKIPPED
    assert world.text("cases/coimbra-weekend.md") == "new plan"
    assert world.text(WEEKEND) == "old plan"
    assert world.text("cases/trip-ideas/porto.md") == "Porto"
    assert world.report("apply")["move_outcomes"]["taken"] == [WEEKEND]


async def test_resume_after_a_crash_between_put_and_delete_deletes_only(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.fail_next["delete"] = [RuntimeError("crash")]
    with pytest.raises(RuntimeError):
        await world.run()
    assert world.manifest()["moves"][WEEKEND]["state"] == "put"
    puts_before = sum(1 for c in world.store.calls if c == ("put", "cases/coimbra-weekend.md"))

    assert await world.run() == EXIT_OK
    assert sum(1 for c in world.store.calls if c == ("put", "cases/coimbra-weekend.md")) == puts_before
    assert world.text("cases/coimbra-weekend.md") == "plan"
    assert world.live(WEEKEND) is None


async def test_resume_with_a_changed_source_puts_its_current_bytes_again(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.fail_next["delete"] = [RuntimeError("crash")]
    with pytest.raises(RuntimeError):
        await world.run()
    world.store.seed(USER, WEEKEND, "plan, with the Saturday museum")

    assert await world.run() == EXIT_OK
    assert world.text("cases/coimbra-weekend.md") == "plan, with the Saturday museum"
    assert world.live(WEEKEND) is None


async def test_a_delete_conflict_is_skipped_and_a_rerun_moves_the_current_bytes(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.before_put.append(lambda: world.store.seed(USER, WEEKEND, "plan, edited by a reminder"))

    assert await world.run() == EXIT_SKIPPED
    assert world.manifest()["moves"][WEEKEND]["state"] == "delete_conflict"
    assert world.text(WEEKEND) == "plan, edited by a reminder"

    assert await world.run() == EXIT_OK
    assert world.text("cases/coimbra-weekend.md") == "plan, edited by a reminder"
    assert world.live(WEEKEND) is None


# ------------------------------------------------------------------------------------------------ M4 references

async def test_m4_rewrites_own_files_and_skips_what_code_or_outside_wrote(world):
    ref = "see workspace:projects/coimbra-weekend.md"
    world.store.seed(USER, WEEKEND, "plan")
    world.store.seed(USER, "references/where.md", ref, origin="chat")
    world.store.seed(USER, "scratch/draft.md", ref, origin="reminder:n1@x")
    world.store.seed(USER, "references/kept.md", ref, read_only=True)
    world.store.seed(USER, "scratch/inbox/routine.md", ref, origin="outside")
    world.store.seed(USER, "references/voice-notes/n1.md", ref, origin="voice:n1")
    world.store.seed(USER, "references/external_tasks/r1.md", ref, origin="background:external-task:t1")

    assert await world.run() == EXIT_OK
    for path, origin in (("references/where.md", "chat"), ("scratch/draft.md", "reminder:n1@x")):
        entry = world.live(path)
        assert world.text(path) == "see workspace:cases/coimbra-weekend.md"
        assert (entry.origin, entry.fire) == (origin, MOVE_REFS_FIRE)
    for path in ("references/kept.md", "scratch/inbox/routine.md", "references/voice-notes/n1.md",
                 "references/external_tasks/r1.md"):
        assert world.text(path) == ref


async def test_m4_rewrites_the_current_skill_version_files_through_a_draft(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.seed(USER, "projects/trip-ideas/porto.md", "Porto")
    await world.skill("trip-keeper", "Keep the trip in workspace:projects/coimbra-weekend.md.",
                      {"steps.md": "Then read projects/trip-ideas/porto.md", "notes.md": "unchanged"})
    await world.skill("body-only", "Keep workspace:projects/coimbra-weekend.md current.", {})
    owner_draft = Skill(name="trip-keeper", description="Keeps the trip plan", body="draft names projects/x.md")
    await world.skills.create_draft(USER, "ab12", owner_draft)

    assert await world.run() == EXIT_OK
    trip = await world.skills.get_current(USER, "trip-keeper")
    files = {f.path: await world.skills.get_file(USER, "trip-keeper", f.sha256) for f in trip.files}
    assert (trip.version, trip.body) == (2, "Keep the trip in workspace:cases/coimbra-weekend.md.")
    assert files == {"steps.md": "Then read cases/trip-ideas/porto.md", "notes.md": "unchanged"}
    body_only = await world.skills.get_current(USER, "body-only")
    assert (body_only.version, body_only.body) == (2, "Keep workspace:cases/coimbra-weekend.md current.")
    assert (await world.skills.get_draft(USER, "ab12")).body == "draft names projects/x.md"


async def test_m4_rewrites_reminder_fields(world):
    world.store.seed(USER, WEEKEND, "plan")
    note_id = await world.note("Trip check", "Update workspace:projects/coimbra-weekend.md and projects/garden-shed/",
                               workspace_file=WEEKEND)
    assert await world.run() == EXIT_OK
    note = await world.notes.get_note(USER, note_id)
    assert note.workspace_file == "cases/coimbra-weekend.md"
    assert note.instruction == "Update workspace:cases/coimbra-weekend.md and projects/garden-shed/"


# ------------------------------------------------------------------------------------------------ M5 inbox

async def test_m5_copies_waiting_items_files_into_the_project_folder(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.seed(USER, "scratch/inbox/quote.md", "Example Hardware Co. quote", origin="outside")
    world.store.seed(USER, "binary_files/felt-invoice.pdf", b"%PDF")
    items = [inbox_item(f"item {n}", user_id=USER, sender_turn=f"chat:t{n}", file_ref=ref) for n, ref in enumerate(
        [f"workspace:{WEEKEND}", "workspace:scratch/inbox/quote.md", "workspace:binary_files/felt-invoice.pdf",
         "workspace:projects/garden-shed/notes.md", "drive:abc:123"])]
    for item in items:
        await world.inbox.put(item)

    assert await world.run() == EXIT_OK
    stored = {i.item_id: i.file_ref for i in await world.inbox.list_open(USER, "garden-shed")}
    id8 = [i.item_id[:8] for i in items]
    assert stored[items[0].item_id] == f"workspace:projects/garden-shed/inbox/{id8[0]}-coimbra-weekend.md"
    assert stored[items[1].item_id] == f"workspace:projects/garden-shed/inbox/outside/{id8[1]}-quote.md"
    assert stored[items[2].item_id] == f"workspace:projects/garden-shed/files/{id8[2]}-felt-invoice.pdf"
    assert stored[items[3].item_id] == "workspace:projects/garden-shed/notes.md"
    assert stored[items[4].item_id] == "drive:abc:123"
    copy = world.live(f"projects/garden-shed/inbox/{id8[0]}-coimbra-weekend.md")
    assert copy.origin == f"background:inbox-handover:{items[0].item_id}"
    assert world.text(f"projects/garden-shed/inbox/{id8[0]}-coimbra-weekend.md") == "plan"
    assert world.text(f"projects/garden-shed/inbox/outside/{id8[1]}-quote.md") == "Example Hardware Co. quote"


async def test_m5_names_a_file_the_move_put_in_the_project_folder_without_a_copy(world):
    world.store.seed(USER, "projects/shed-check.md", "check the felt")
    await world.note("Shed check", "Run it", workspace_file="projects/shed-check.md", project_slug="garden-shed")
    item = inbox_item(user_id=USER, file_ref="workspace:projects/shed-check.md")
    await world.inbox.put(item)

    assert await world.run() == EXIT_OK
    [stored] = await world.inbox.list_open(USER, "garden-shed")
    assert stored.file_ref == "workspace:projects/garden-shed/shed-check.md"
    assert [e.path for e in await world.store.list(USER, "projects/garden-shed/") if e.live] \
        == ["projects/garden-shed/shed-check.md"]


# ------------------------------------------------------------------------------------------------ M7 reverse

async def test_reverse_restores_current_bytes_reverts_matching_references_and_reports_later_work(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.seed(USER, "references/where.md", "see workspace:projects/coimbra-weekend.md")
    kept_id = await world.note("Trip check", "Read workspace:projects/coimbra-weekend.md", workspace_file=WEEKEND)
    edited_id = await world.note("Trip pack", "Pack for workspace:projects/coimbra-weekend.md")
    assert await world.run() == EXIT_OK

    world.store.seed(USER, "cases/coimbra-weekend.md", "plan, booked the hotel")            # the bot's write after cutover
    world.store.seed(USER, "cases/lisbon-trip.md", "new case")
    await world.notes.update_note(NoteUpdate(note_id=edited_id, user_id=USER, instruction="Pack light"))
    later_id = await world.note("Lisbon", "Read workspace:cases/lisbon-trip.md")
    notes_docs = world.db.collection(world.env.orchestrator_notes_collection).docs
    for note_id in (kept_id, edited_id):
        notes_docs[note_id]["created_at"] = NOW - timedelta(days=1)
    notes_docs[later_id]["created_at"] = NOW + timedelta(hours=1)

    code = await world.run("reverse", reverse=manifest_path(world.out_dir, USER))
    assert code == EXIT_SKIPPED                                       # the edited reminder is not reverted
    assert world.text(WEEKEND) == "plan, booked the hotel"
    gone = world.store.versions_of(USER, "cases/coimbra-weekend.md")[-1]
    assert (gone.live, gone.deleted_by, gone.renamed_to) == (False, MOVE_BACK_ORIGIN, WEEKEND)
    assert world.text("references/where.md") == "see workspace:projects/coimbra-weekend.md"
    kept = await world.notes.get_note(USER, kept_id)
    assert (kept.workspace_file, kept.instruction) == (WEEKEND, "Read workspace:projects/coimbra-weekend.md")
    assert (await world.notes.get_note(USER, edited_id)).instruction == "Pack light"
    report = world.report("reverse")
    assert report["cases_files_not_in_manifest"] == ["cases/lisbon-trip.md"]
    assert [r["note_id"] for r in report["reminders_after_cutover_naming_cases"]] == [later_id]


# ------------------------------------------------------------------------------------------------ data-safety review

async def test_a_rerun_never_overwrites_a_cases_file_the_bot_wrote_and_m4_rewrote(world):
    world.store.seed(USER, WEEKEND, "old plan")
    world.store.seed(USER, "projects/trip-ideas/porto.md", "Porto")
    world.store.seed(USER, "cases/coimbra-weekend.md", "new plan; see workspace:projects/trip-ideas/porto.md",
                     origin="chat")

    assert await world.run() == EXIT_SKIPPED
    assert world.live("cases/coimbra-weekend.md").fire == MOVE_REFS_FIRE
    assert await world.run() == EXIT_SKIPPED
    assert world.text("cases/coimbra-weekend.md") == "new plan; see workspace:cases/trip-ideas/porto.md"
    assert world.text(WEEKEND) == "old plan"


async def test_a_stamped_destination_without_an_in_flight_record_is_taken(world):
    world.store.seed(USER, WEEKEND, "old plan")
    world.store.seed(USER, "cases/coimbra-weekend.md", "someone's file", fire=MOVE_FIRE)
    assert await world.run() == EXIT_SKIPPED
    assert world.text("cases/coimbra-weekend.md") == "someone's file"
    assert world.text(WEEKEND) == "old plan"


async def test_links_to_a_file_that_did_not_move_stay(world):
    world.store.seed(USER, WEEKEND, "old plan")
    world.store.seed(USER, "cases/coimbra-weekend.md", "someone else's new case", origin="chat")
    world.store.seed(USER, "references/where.md", "see workspace:projects/coimbra-weekend.md")
    note_id = await world.note("Trip", "Read it", workspace_file=WEEKEND)

    assert await world.run() == EXIT_SKIPPED
    assert world.text("references/where.md") == "see workspace:projects/coimbra-weekend.md"
    assert (await world.notes.get_note(USER, note_id)).workspace_file == WEEKEND
    assert world.text(WEEKEND) == "old plan"


async def test_an_f9_target_the_project_holds_sends_the_file_to_cases_and_the_reverse_restores_it(world):
    world.store.seed(USER, "projects/notes.md", "top-level notes")
    world.store.seed(USER, "projects/garden-shed/notes.md", "the project's own notes", origin="chat")
    note_id = await world.note("Shed", "Read workspace:projects/notes.md", workspace_file="projects/notes.md",
                               project_slug="garden-shed")

    assert await world.run() == EXIT_OK
    assert world.text("cases/notes.md") == "top-level notes"
    assert world.text("projects/garden-shed/notes.md") == "the project's own notes"
    note = await world.notes.get_note(USER, note_id)
    assert (note.workspace_file, note.instruction) == ("cases/notes.md", "Read workspace:cases/notes.md")
    assert await world.run() == EXIT_OK                                  # nothing left to move

    assert await world.run("reverse", reverse=manifest_path(world.out_dir, USER)) == EXIT_OK
    assert world.text("projects/notes.md") == "top-level notes"
    assert world.text("projects/garden-shed/notes.md") == "the project's own notes"
    assert world.text("cases/notes.md") is None
    note = await world.notes.get_note(USER, note_id)
    assert (note.workspace_file, note.instruction) == ("projects/notes.md", "Read workspace:projects/notes.md")


async def test_a_move_in_flight_to_another_destination_is_a_hard_hit(world):
    world.store.seed(USER, "projects/shed-check.md", "check the felt")
    world.store.fail_next["delete"] = [RuntimeError("crash")]
    with pytest.raises(RuntimeError):
        await world.run()
    await world.note("Shed", "Run it", workspace_file="projects/shed-check.md", project_slug="garden-shed")

    assert await world.run() == EXIT_HARD
    assert any("in flight" in line for line in world.lines)
    assert world.text("projects/shed-check.md") == "check the felt"
    assert world.text("projects/garden-shed/shed-check.md") is None


async def test_the_reverse_leaves_a_destination_deleted_and_created_again_where_it_is(world):
    world.store.seed(USER, WEEKEND, "plan")
    assert await world.run() == EXIT_OK
    moved = world.live("cases/coimbra-weekend.md")
    await world.store.delete(USER, "cases/coimbra-weekend.md", moved.generation, WorkspaceDeleteMeta(deleted_by="chat"))
    world.store.seed(USER, "cases/coimbra-weekend.md", "another weekend, a new case")

    assert await world.run("reverse", reverse=manifest_path(world.out_dir, USER)) == EXIT_SKIPPED
    assert world.text("cases/coimbra-weekend.md") == "another weekend, a new case"
    assert world.text(WEEKEND) is None
    [kept] = world.report("reverse")["not_reverted"]
    assert (kept["kind"], kept["what"]) == ("move", WEEKEND)


async def test_the_reverse_survives_an_erased_old_version_and_puts_links_back(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.seed(USER, "scratch/draft.md", "see workspace:projects/coimbra-weekend.md")
    assert await world.run() == EXIT_OK
    del world.store.objects[(USER, "scratch/draft.md")][0]         # the bucket's lifecycle erased the old version

    assert await world.run("reverse", reverse=manifest_path(world.out_dir, USER)) == EXIT_OK
    assert world.text("scratch/draft.md") == "see workspace:projects/coimbra-weekend.md"
    assert world.text(WEEKEND) == "plan"
    assert world.report("reverse")["links_reverted"][0]["why"] == "the old version is gone"


async def test_the_reverse_puts_back_links_in_moved_files_and_in_references_changed_since(world):
    world.store.seed(USER, WEEKEND, "Plan, see workspace:projects/trip-ideas/porto.md")
    world.store.seed(USER, "projects/trip-ideas/porto.md", "Porto")
    world.store.seed(USER, "references/where.md", "trip: workspace:projects/coimbra-weekend.md")
    note_id = await world.note("Trip", "Read workspace:projects/coimbra-weekend.md")
    assert await world.run() == EXIT_OK
    world.store.seed(USER, "references/where.md", "trip: workspace:cases/coimbra-weekend.md, hotel booked")
    await world.notes.update_note(NoteUpdate(note_id=note_id, user_id=USER,
                                             instruction="Read workspace:cases/coimbra-weekend.md on Friday"))

    assert await world.run("reverse", reverse=manifest_path(world.out_dir, USER)) == EXIT_OK
    assert world.text(WEEKEND) == "Plan, see workspace:projects/trip-ideas/porto.md"
    assert world.text("projects/trip-ideas/porto.md") == "Porto"
    assert world.text("references/where.md") == "trip: workspace:projects/coimbra-weekend.md, hotel booked"
    assert (await world.notes.get_note(USER, note_id)).instruction \
        == "Read workspace:projects/coimbra-weekend.md on Friday"


async def test_a_reminder_is_rewritten_from_its_value_at_the_write(world):
    world.store.seed(USER, WEEKEND, "plan")
    note_id = await world.note("Trip", "Read workspace:projects/coimbra-weekend.md")
    docs = world.db.collection(world.env.orchestrator_notes_collection).docs

    def owner_edits() -> None:
        docs[note_id]["instruction"] = "Read workspace:projects/coimbra-weekend.md and pack"
    world.store.before_put.append(owner_edits)                       # during the move, after the preflight read

    assert await world.run() == EXIT_OK
    assert (await world.notes.get_note(USER, note_id)).instruction \
        == "Read workspace:cases/coimbra-weekend.md and pack"


async def test_a_skill_saved_since_it_was_read_is_skipped(world, monkeypatch):
    world.store.seed(USER, WEEKEND, "plan")
    await world.skill("trip-keeper", "Keep workspace:projects/coimbra-weekend.md current.", {})
    docs = world.db.collection(world.env.skills_collection).docs
    listed = world.skills.list_current

    async def list_then_owner_saves(user_id):
        skills = await listed(user_id)
        docs[f"{USER}:trip-keeper"]["current"] = 7
        return skills
    monkeypatch.setattr(world.skills, "list_current", list_then_owner_saves)

    assert await world.run() == EXIT_SKIPPED
    assert (await world.skills.get_current(USER, "trip-keeper")).body \
        == "Keep workspace:projects/coimbra-weekend.md current."
    assert world.manifest()["skills"][0]["state"] == "skipped_changed"


async def test_a_reference_write_is_recorded_before_it_is_made(world, monkeypatch):
    world.store.seed(USER, WEEKEND, "plan")
    note_id = await world.note("Trip", "Read workspace:projects/coimbra-weekend.md")

    async def crash(_update):
        raise RuntimeError("crash")
    monkeypatch.setattr(world.notes, "update_note", crash)
    with pytest.raises(RuntimeError):
        await world.run()
    [rec] = world.manifest()["reminders"]
    assert (rec["note_id"], rec["state"]) == (note_id, "intent")
    assert rec["after"] == {"instruction": "Read workspace:cases/coimbra-weekend.md"}


async def test_the_reverse_compares_a_file_by_its_bytes_not_its_generation(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.seed(USER, "references/where.md", "see workspace:projects/coimbra-weekend.md")
    assert await world.run() == EXIT_OK
    world.store.seed(USER, "references/where.md", "see workspace:cases/coimbra-weekend.md")   # same bytes, new version

    assert await world.run("reverse", reverse=manifest_path(world.out_dir, USER)) == EXIT_OK
    assert world.text("references/where.md") == "see workspace:projects/coimbra-weekend.md"
    assert world.report("reverse")["reverted"]["files"] == 1


# ------------------------------------------------------------------------------------------------ second review

async def test_a_conflicted_move_finishes_on_a_rerun_and_then_gets_its_links(world):
    world.store.seed(USER, "projects/trip-ideas/porto.md", "Porto")
    world.store.seed(USER, WEEKEND, "plan, see workspace:projects/trip-ideas/porto.md")
    world.store.before_put.extend([
        lambda: None,                                                                  # porto's put
        lambda: world.store.seed(USER, WEEKEND, "plan and museum, see workspace:projects/trip-ideas/porto.md"),
    ])

    assert await world.run() == EXIT_SKIPPED
    assert world.manifest()["moves"][WEEKEND]["state"] == "delete_conflict"
    assert world.live("cases/coimbra-weekend.md").fire == MOVE_FIRE               # M4 left the move's own put alone

    assert await world.run() == EXIT_OK
    assert world.text("cases/coimbra-weekend.md") == "plan and museum, see workspace:cases/trip-ideas/porto.md"
    assert world.live(WEEKEND) is None


async def test_the_reverse_puts_back_only_links_to_files_that_went_back(world):
    world.store.seed(USER, WEEKEND, "plan")
    world.store.seed(USER, "projects/trip-ideas/porto.md", "Porto")
    world.store.seed(USER, "references/where.md",
                     "trip: workspace:projects/coimbra-weekend.md, city: workspace:projects/trip-ideas/porto.md")
    note_id = await world.note("Trip", "Read workspace:projects/coimbra-weekend.md and projects/trip-ideas/porto.md")
    assert await world.run() == EXIT_OK
    porto = world.live("cases/trip-ideas/porto.md")
    await world.store.delete(USER, "cases/trip-ideas/porto.md", porto.generation, WorkspaceDeleteMeta(deleted_by="chat"))
    world.store.seed(USER, "cases/trip-ideas/porto.md", "another Porto case")

    assert await world.run("reverse", reverse=manifest_path(world.out_dir, USER)) == EXIT_SKIPPED
    assert world.text(WEEKEND) == "plan"
    assert world.text("cases/trip-ideas/porto.md") == "another Porto case"
    assert world.text("references/where.md") \
        == "trip: workspace:projects/coimbra-weekend.md, city: workspace:cases/trip-ideas/porto.md"
    assert (await world.notes.get_note(USER, note_id)).instruction \
        == "Read workspace:projects/coimbra-weekend.md and cases/trip-ideas/porto.md"

    assert await world.run("reverse", reverse=manifest_path(world.out_dir, USER)) == EXIT_SKIPPED
    assert world.text(WEEKEND) == "plan"
