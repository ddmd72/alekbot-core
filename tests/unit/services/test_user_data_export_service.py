"""The GDPR export's archive entries over real stores (tests/support/user_data_export_world.py): what each file holds,
what never appears, what the manifest says, and that records are produced one at a time."""
import json
from datetime import datetime, timezone

import pytest

from src.domain.user_data_export import ExportArea, SECRET_FIELDS
from src.ports.user_data_export_source import UserDataExportSource
from tests.support.user_data_export_world import ALEX, ALEX_ACC, CARD_VECTOR, EXACT, SECRETS, ExportWorld


@pytest.fixture
async def world():
    w = ExportWorld()
    await w.seed_alex()
    return w


async def test_every_area_has_its_file_and_the_manifest_comes_last(world):
    names = [chunk.name async for chunk in world.service.export(ALEX, ALEX_ACC)]
    files = list(dict.fromkeys(names))
    assert files[-1] == "manifest.json" and files[:3] == ["profile.json", "settings.json", "consents.json"]
    assert {a.value for a in ExportArea} <= set(files)
    assert {"drive/connections.jsonl", "workspace/files.jsonl", "uploads/files.jsonl"} <= set(files)


async def test_only_the_users_own_documents_are_exported(world):
    files = await world.files()
    facts = {r["id"]: r["data"]["text"] for r in world.records(files, "memory/facts.jsonl")}
    assert facts == {"f1": "Alex lives on Oak Street", "f2": "Alex plays chess"}
    assert [r["id"] for r in world.records(files, "conversations/sessions.jsonl")] == [f"{ALEX}:chan"]
    assert [r["data"]["subject"] for r in world.records(files, "mail/indexed_emails.jsonl")] == ["Lease"]
    assert [r["id"] for r in world.records(files, "workspace/files.jsonl")] == ["bin/photo.bin", "notes/plan.md"]
    everything = b"".join(files.values()).decode("utf-8").lower()
    assert "clara" not in everything and "passport" not in everything


async def test_facts_keep_every_state_and_lifecycle_field(world):
    data = {r["id"]: r["data"] for r in world.records(await world.files(), "memory/facts.jsonl")}
    assert data["f2"]["state"] == "stale" and data["f1"]["lineage_id"] == "l-f1" and data["f1"]["version"] == 1
    assert data["f1"]["created_at"] == "2026-03-01T09:30:00+00:00"


async def test_a_mail_card_vector_reads_back_exactly(world):
    files = await world.files()
    [mail] = world.records(files, "mail/indexed_emails.jsonl")
    assert mail["data"]["card_vector"] == CARD_VECTOR and mail["data"]["card_vector"][0] == EXACT
    assert mail["data"]["card_text"] == "Alex signs a lease"
    [state] = world.records(files, "mail/indexing_state.jsonl")
    assert state["id"] == f"{ALEX}_gmail"


async def test_drive_transcripts_come_whole_notes_with_versions_records_without_vectors(world):
    files = await world.files()
    [transcript] = world.records(files, "drive/transcripts.jsonl")
    assert [s["text"] for s in transcript["data"]["segments"]] == ["first", "second"]
    assert "token" not in transcript["data"] and "parts" not in transcript["data"]
    [note] = world.records(files, "drive/notes.jsonl")
    assert note["data"]["versions"] == {"v1": {"text": "Plan notes"}} and note["data"]["note_vector"] == CARD_VECTOR
    [record] = world.records(files, "drive/index_records.jsonl")
    assert "card_vector" not in record["data"] and record["data"]["has_card_vector"] is True


async def test_skills_carry_their_versions_and_files(world):
    [skill] = world.records(await world.files(), "skills/skills.jsonl")
    assert skill["data"]["versions"]["v2"] == {"description": "second"}
    assert skill["data"]["files"] == {"sha1": {"content": "# greet"}}


async def test_workspace_text_is_inline_and_binary_is_base64(world):
    by_path = {r["id"]: r["data"] for r in world.records(await world.files(), "workspace/files.jsonl")}
    assert by_path["notes/plan.md"]["content"] == "# Plan\nOak Street" and by_path["notes/plan.md"]["encoding"] == "utf-8"
    assert by_path["bin/photo.bin"]["encoding"] == "base64" and by_path["bin/photo.bin"]["content"] == "//4AAQ=="


async def test_a_binary_file_over_the_cap_is_listed_without_content(world, monkeypatch):
    from src.services import user_data_export_service
    monkeypatch.setattr(user_data_export_service, "BINARY_FILE_CAP_BYTES", 2)
    by_path = {r["id"]: r["data"] for r in world.records(await world.files(), "workspace/files.jsonl")}
    assert by_path["bin/photo.bin"]["encoding"] == "omitted" and "content" not in by_path["bin/photo.bin"]


async def test_uploaded_files_are_metadata_only(world):
    [upload] = world.records(await world.files(), "uploads/files.jsonl")
    assert upload == {"id": "lease.pdf", "data": {"name": "lease.pdf", "content_type": "application/pdf", "size": 1234,
                                                   "updated": "2026-03-01T09:30:00+00:00"}}


async def test_the_manifest_names_the_user_the_addresses_the_drives_and_the_counts(world):
    manifest = json.loads((await world.files())["manifest.json"])
    assert (manifest["format"], manifest["version"], manifest["user_id"], manifest["account_id"]) == (
        "alek-export", 1, ALEX, ALEX_ACC)
    assert manifest["exported_at"] == datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc).isoformat()
    assert manifest["mail_addresses"] == ["owner@example.com"]
    [drive] = manifest["drive_connections"]
    assert (drive["kind"], drive["label"], drive["state"], drive["connection_id"]) == (
        "microsoft_onedrive", "alex@example.org", "disconnected", "conn-1")
    assert drive["drive_identity"] and drive["disconnected_at"]
    counts = {f["name"]: f.get("records") for f in manifest["files"]}
    assert counts["memory/facts.jsonl"] == 2 and counts["workspace/files.jsonl"] == 2
    assert counts["uploads/files.jsonl"] == 1
    assert "record_format" in manifest and manifest["not_exported"] and manifest["unavailable"] == []


async def test_a_disconnected_drive_is_exported_while_its_data_exists(world):
    files = await world.files()
    [conn] = world.records(files, "drive/connections.jsonl")
    assert conn["data"]["state"] == "disconnected" and "credential_id" not in conn["data"]
    assert len(world.records(files, "drive/transcripts.jsonl")) == 1


async def test_no_secret_reaches_any_entry(world):
    world.put(world.env.domain_email_facts_collection, f"{ALEX}_e2", {
        "user_id": ALEX, "subject": "Keys", "nested": {"refresh_token": "rt-old", "pin_digest": "pin-digest-xyz"}})
    world.put(world.env.skills_collection, f"{ALEX}:keys", {"user_id": ALEX, "name": "keys",
                                                           "client_secret": "worker-key-xyz"})
    files = await world.files()
    text = b"".join(files.values()).decode("utf-8")
    for secret in SECRETS:
        assert secret not in text
    for name in SECRET_FIELDS:
        assert f'"{name}"' not in text
    [mail] = [r for r in world.records(files, "mail/indexed_emails.jsonl") if r["id"] == f"{ALEX}_e2"]
    assert mail["data"]["nested"] == {} and mail["data"]["subject"] == "Keys"


async def test_the_profile_holds_the_user_and_the_account_and_consents_the_settings(world):
    files = await world.files()
    profile = json.loads(files["profile.json"])
    assert profile["user"]["display_name"] == "Alex" and profile["account"]["account_id"] == ALEX_ACC
    consents = json.loads(files["settings.json"])
    assert "iam_policy" not in profile["account"] and "usr-2" not in files["profile.json"].decode("utf-8")
    assert consents["settings"]["gmail_auto_index"] is False
    assert consents["drive_connections"][0]["transcribe_enabled"] is False


async def test_a_store_a_deployment_lacks_is_listed_in_the_manifest(world):
    service = world.build(workspace=None, uploads=None, drive_connections=None)
    files = {}
    async for chunk in service.export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)
    assert json.loads(bytes(files["manifest.json"]))["unavailable"] == [
        "drive/connections.jsonl", "workspace/files.jsonl", "uploads/files.jsonl"]


async def test_records_are_produced_one_at_a_time(world):
    pulled = []

    class Counting(UserDataExportSource):
        def documents(self, area, scope):
            async def gen():
                async for doc in world.source.documents(area, scope):
                    pulled.append(area)
                    yield doc
            return gen()

    seen_facts = 0
    async for chunk in world.build(source=Counting()).export(ALEX, ALEX_ACC):
        if chunk.name == "memory/facts.jsonl" and chunk.data:
            seen_facts += 1
            # a record handed on means the source has produced no more than that many of this area
            assert pulled.count(ExportArea.FACTS) == seen_facts
    assert seen_facts == 2


async def test_a_failed_read_aborts_the_export(world):
    class Failing(UserDataExportSource):
        def documents(self, area, scope):
            async def gen():
                if area is ExportArea.SESSIONS:
                    raise RuntimeError("store down")
                async for doc in world.source.documents(area, scope):
                    yield doc
            return gen()

    with pytest.raises(RuntimeError):
        async for _ in world.build(source=Failing()).export(ALEX, ALEX_ACC):
            pass


async def test_the_manifest_records_what_it_leaves_out(world):
    text = " ".join(json.loads((await world.files())["manifest.json"])["not_exported"])
    assert "email exclusion" in text and "notification state" in text and "iam_policy" in text


async def test_consents_hold_the_accepted_records_and_settings_the_feature_switches(world):
    files = await world.files()
    assert json.loads(files["consents.json"]) == [{"kind": "terms", "version": "2026-12-01",
                                                   "accepted_at": "2026-03-01T09:30:00+00:00"}]
    assert "consents" not in json.loads(files["settings.json"])
    names = [f["name"] for f in json.loads(files["manifest.json"])["files"]]
    assert {"settings.json", "consents.json"} <= set(names)


async def test_the_projects_area_holds_the_records_without_the_provenance_key_and_the_stored_turns(world):
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.project import ProjectExecutionSetting
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.firestore_eval import EvalDb

    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    await sessions.create_project(ALEX, "demo-project", "demo-template",
                                  ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED),
                                  state_snapshot="# State\nTopic alpha")
    await sessions.create_project("usr-2", "other-project", "demo-template",
                                  ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED))
    started = await sessions.mark_owner_turn_start(ALEX, "demo-project")
    await sessions.append_owner_turn(ALEX, "demo-project", turn_id="t1", started_at=started, text="plan the week",
                                     tool_activity="Tool call: workspace({})", answer="Monday: topic alpha",
                                     prompt_tokens=100)
    await sessions.append_member_turn(ALEX, "demo-project", turn_id="t2", author_user_id="usr-2",
                                      author_display_name="Member", text="the venue changed",
                                      prompt_text="Member: the venue changed")
    service = world.build(projects=store)

    files = {}
    async for chunk in service.export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)
    files = {name: bytes(data) for name, data in files.items()}

    [project] = world.records(files, "projects/projects.jsonl")
    assert project["id"] == "demo-project" and project["data"]["state_snapshot"] == "# State\nTopic alpha"
    assert project["data"]["template"] == "demo-template"
    assert "provenance_key" not in project["data"] and b"amber-falcon-river" not in b"".join(files.values())
    turns = world.records(files, "projects/turns.jsonl")
    assert [(t["id"], t["data"]["kind"], t["data"]["text"]) for t in turns] == [
        ("demo-project:1", "owner", "plan the week"), ("demo-project:2", "member", "the venue changed")]
    assert turns[0]["data"]["tool_activity"] == "Tool call: workspace({})" and turns[0]["data"]["slug"] == "demo-project"
    counts = {f["name"]: f.get("records") for f in json.loads(files["manifest.json"])["files"]}
    assert (counts["projects/projects.jsonl"], counts["projects/turns.jsonl"]) == (1, 2)


async def test_a_turns_native_items_stay_out_of_the_export(world):
    """NATIVE_TURN_HISTORY_RFC §4.3: the export reads the text form; a turn's provider items are a cache of the
    provider's, opaque, and never exported."""
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.llm import NativeItems
    from src.domain.project import ProjectExecutionSetting
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.firestore_eval import EvalDb

    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    await sessions.create_project(ALEX, "demo-project", "demo-template",
                                  ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE))
    native = NativeItems(provider="openai", model="gpt-6.2-sol",
                         items=[{"type": "reasoning", "id": "rs_1", "encrypted_content": "enc-opaque-blob"}])
    started = await sessions.mark_owner_turn_start(ALEX, "demo-project")
    await sessions.append_owner_turn(ALEX, "demo-project", turn_id="t1", started_at=started, text="order the felt",
                                     tool_activity="", answer="Ordered.", prompt_tokens=100, native=native)
    service = world.build(projects=store)

    files = {}
    async for chunk in service.export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)

    [turn] = world.records({k: bytes(v) for k, v in files.items()}, "projects/turns.jsonl")
    assert turn["data"]["answer"] == "Ordered." and "native" not in turn["data"]
    assert b"enc-opaque-blob" not in b"".join(bytes(v) for v in files.values())


async def test_the_projects_area_holds_a_projects_mode_history_in_its_record(world):
    from datetime import datetime, timezone

    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.project import ProjectExecutionSetting
    from src.domain.project_mode import ProjectModeEntry
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.firestore_eval import EvalDb

    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    since = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    await sessions.create_project(ALEX, "garden-shed", "goal",
                                  ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED),
                                  modes=[ProjectModeEntry(mode="goal-shaping", since=since, generation=0)])
    service = world.build(projects=store)

    files = {}
    async for chunk in service.export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)
    files = {name: bytes(data) for name, data in files.items()}

    [project] = world.records(files, "projects/projects.jsonl")
    assert [(m["mode"], m["generation"], m["proposal"]) for m in project["data"]["modes"]] == [
        ("goal-shaping", 0, None)]
    assert project["data"]["session"]["modes_logged"] == 0


async def test_the_projects_area_holds_each_projects_waiting_inbox_items_only(world):
    # PROJECT_INBOX_RFC S1: the open items are the owner's data; a taken one lives in the turn that showed it.
    from src.adapters.firestore_project_inbox import FirestoreProjectInbox
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.project import ProjectExecutionSetting
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.firestore_eval import EvalDb
    from tests.support.project_inbox_items import T0, inbox_item

    db = EvalDb()
    store, inbox = FirestoreProjectStore(db, "eval_projects"), FirestoreProjectInbox(db, "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    setting = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED)
    await sessions.create_project(ALEX, "garden-shed", "demo-template", setting)
    waiting, shown = (inbox_item(text, user_id=ALEX, sender_turn=turn) for text, turn in (
        ("The roofing felt is ordered.", "chat:t1"), ("The door hinge is in.", "chat:t2")))
    for item in (waiting, shown):
        await inbox.put(item)
    await inbox.hold_open(ALEX, "garden-shed", "turn-a", T0)
    await inbox.take(ALEX, "garden-shed", "turn-a", [shown.item_id], 1, 0, T0)
    await inbox.put(inbox_item("for another owner", user_id="usr-2"))

    files = {}
    async for chunk in world.build(projects=store, inbox=inbox).export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)
    files = {name: bytes(data) for name, data in files.items()}

    [record] = world.records(files, "projects/inbox.jsonl")
    assert record["id"] == f"garden-shed:{waiting.item_id}"
    assert (record["data"]["slug"], record["data"]["text"], record["data"]["state"]) == (
        "garden-shed", "The roofing felt is ordered.", "new")
    counts = {f["name"]: f.get("records") for f in json.loads(files["manifest.json"])["files"]}
    assert counts["projects/inbox.jsonl"] == 1


async def test_the_projects_area_holds_every_awaiting_answers_entry_open_and_closed(world):
    from datetime import datetime, timezone

    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.project import ProjectExecutionSetting
    from src.domain.project_awaiting_answers import AskDraft, AskOutcome, AskVerdict
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.fake_project_awaiting_answers import FakeProjectAwaitingAnswers
    from tests.support.firestore_eval import EvalDb

    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    await sessions.create_project(ALEX, "garden-shed", "demo-template",
                                  ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED))
    now = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    log = FakeProjectAwaitingAnswers()
    for question in ("Which roofing felt to order", "The research worker's felt comparison"):
        await log.record(ALEX, "garden-shed", AskDraft(asked="owner", question=question, why="order the felt"),
                         now.date(), now)
    await log.close(ALEX, "garden-shed", AskVerdict("A1", AskOutcome.ANSWERED), "fold-1", now)

    files = {}
    async for chunk in world.build(projects=store, awaiting_answers=log).export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)
    files = {name: bytes(data) for name, data in files.items()}

    records = world.records(files, "projects/awaiting_answers.jsonl")
    assert [(r["id"], r["data"]["state"]) for r in records] == [("garden-shed:A1", "closed"),
                                                               ("garden-shed:A2", "open")]
    counts = {f["name"]: f.get("records") for f in json.loads(files["manifest.json"])["files"]}
    assert counts["projects/awaiting_answers.jsonl"] == 2


async def test_the_projects_area_holds_each_coaching_programme_whole(world):
    """The twelfth source (COACHING_PLATFORM_RFC §5.7): each project's programme root and every record, under their
    stored names, read through the real store and composition's callable; a project with no programme adds nothing."""
    from src.adapters.firestore_coaching_store import FirestoreCoachingStore
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.composition.coaching_setup import coaching_export
    from src.domain.coaching.records import ProgrammeRoot
    from src.domain.coaching.store_calls import CommitNames, CommitWrites
    from src.domain.project import ProjectExecutionSetting
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.coaching_store_kit import DAY, SCHEMA, at, drill, kernel_values
    from tests.support.firestore_eval import EvalDb

    db = EvalDb()
    store = FirestoreProjectStore(db, "eval_projects")
    coaching = FirestoreCoachingStore(db, "eval_projects", "eval_coaching_client_days", SCHEMA)
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    setting = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED)
    for slug in ("toy-programme", "garden-shed"):
        await sessions.create_project(ALEX, slug, "demo-template", setting)
    await coaching.create_root(ALEX, "toy-programme", ProgrammeRoot("toy", 1, at(DAY), DAY))
    await coaching.commit(ALEX, "toy-programme", CommitNames(),
                          lambda reads: CommitWrites(records=kernel_values()[:2] + (drill("ev-1"),)))

    files = {}
    async for chunk in world.build(projects=store, coaching=coaching_export(coaching)).export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)
    files = {name: bytes(data) for name, data in files.items()}

    records = world.records(files, "projects/coaching.jsonl")
    assert [r["id"] for r in records] == ["toy-programme:coaching_programme/root",
                                          "toy-programme:coaching_values/val-1", "toy-programme:coaching_values/val-2",
                                          "toy-programme:coaching_evidence/ev-1"]
    assert records[0]["data"] == {"slug": "toy-programme", "package": "toy", "form_version": 1,
                                  "created_at": at(DAY).isoformat(), "start_on": "2027-03-08"}
    window = records[1]["data"]
    assert window["fields"] == {"value": "07:30:00"} and window["envelope"]["on"] == "2027-03-08"
    assert records[2]["data"]["fields"] == {"value": 2} and records[3]["data"]["answer_text"]
    counts = {f["name"]: f.get("records") for f in json.loads(files["manifest.json"])["files"]}
    assert counts["projects/coaching.jsonl"] == 4


async def test_a_graph_without_the_project_store_has_no_projects_area(world):
    files = await world.files()
    assert "projects/projects.jsonl" not in files and "projects/turns.jsonl" not in files


async def test_the_projects_area_holds_no_generation_key_after_a_cut(world):
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.project import PendingFold, ProjectExecutionSetting, SessionCut
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.firestore_eval import EvalDb

    store = FirestoreProjectStore(EvalDb(), "eval_projects", draw_key=lambda: "second-draw-key")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    project = await sessions.create_project(
        ALEX, "demo-project", "demo-template", ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED))
    await store.save_pending_fold(ALEX, "demo-project", PendingFold(
        fold_id="f1", generation=0, active_from_seq=1, kept_seqs=[], output={}, stored_at=project.created_at))
    assert await store.commit_cut(ALEX, "demo-project", SessionCut(
        fold_id="f1", expected_generation=0, active_from_seq=1, state_snapshot="# State"))
    assert (await store.get_project(ALEX, "demo-project")).session.generation_key == "second-draw-key"
    service = world.build(projects=store)

    files = {}
    async for chunk in service.export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)
    blob = b"".join(bytes(d) for d in files.values())

    assert b"second-draw-key" not in blob and b"generation_key" not in blob and b"amber-falcon-river" not in blob


async def test_the_projects_area_holds_a_projects_subprojects_and_each_open_ones_snapshot(world):
    """Subprojects (SP10): the parts and the structure events are on the record, and the snapshot of each open part
    rides beside the project's own, as the last fold left it."""
    from datetime import datetime, timezone

    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.project import PendingFold, ProjectExecutionSetting, SessionCut
    from src.domain.project_mode import ProjectModeEntry
    from src.domain.subproject import StructureChange, StructureEvent, StructureEventKind, Subproject
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from tests.support.firestore_eval import EvalDb

    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    at = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    project = await sessions.create_project(
        ALEX, "oak-street", "area", ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED),
        modes=[ProjectModeEntry(mode="area-standard", since=at, generation=0)])
    shed = Subproject(id="S1", title="Garden shed", description="A dry garden shed, felt 10 m2", template="goal",
                      modes=[ProjectModeEntry(mode="goal-dispatcher", since=at, generation=0)], created_at=at,
                      generation=0, proposal="K7")
    opened = StructureEvent(kind=StructureEventKind.OPENED, subproject="S1", at=at, proposal="K7",
                            value="goal-dispatcher", title="Garden shed", template="goal", brief="Purpose: a dry shed.")
    assert (await store.change_structure(ALEX, "oak-street", StructureChange(
        opens=(shed,), closes={}, modes={}, names={}, events=(opened,), proposal="K7",
        expected_digest=None))).value == "applied"
    await store.save_pending_fold(ALEX, "oak-street", PendingFold(
        fold_id="f1", generation=0, active_from_seq=1, kept_seqs=[], output={}, stored_at=project.created_at,
        structure_through=1, subprojects_folded={"S1": False}))
    assert await store.commit_cut(ALEX, "oak-street", SessionCut(
        fold_id="f1", expected_generation=0, active_from_seq=1, state_snapshot="# State",
        subproject_snapshots={"S1": "## Next step\nOrder the felt."}, structure_logged=1))
    service = world.build(projects=store)

    files = {}
    async for chunk in service.export(ALEX, ALEX_ACC):
        files.setdefault(chunk.name, bytearray()).extend(chunk.data)

    [record] = world.records({k: bytes(v) for k, v in files.items()}, "projects/projects.jsonl")
    data = record["data"]
    assert [(c["id"], c["title"]) for c in data["subprojects"]] == [("S1", "Garden shed")]
    assert [(e["kind"], e["subproject"], e["brief"]) for e in data["structure"]] == [
        ("opened", "S1", "Purpose: a dry shed.")]
    assert data["session"]["structure_logged"] == 1
    assert data["subproject_snapshots"] == {"S1": "## Next step\nOrder the felt."}
