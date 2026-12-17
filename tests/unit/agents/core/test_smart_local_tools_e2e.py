"""P14 card F: Smart's three local writing tools, end to end (TEST_COVERAGE_SYSTEMIC_RFC §5 P14).

A real `SmartResponseAgent` (card A's `smart_rig`) over a scripted `LLMPort`; its tool loop, the local tool handlers,
`MemoryFactService`, `SkillService` and `WorkspaceService` run for real, over the real Firestore repositories on
`EvalDb` and the real GCS workspace adapter on the GCS fake. Assertions are on stored documents, stored objects, the
session history and the tool result the model received. Every declared field of the three tools is sent by a scripted
call (the calls are module constants; the last test checks them against the declarations).
"""
from tests.support.drive_access_stub import allow_access
from typing import Any, Dict

from src.adapters.firestore_memory_fact_draft_repository import FirestoreMemoryFactDraftRepository
from src.adapters.firestore_skill_repository import FirestoreSkillRepository
from src.adapters.gcs_file_storage_adapter import GcsFileStorageAdapter
from src.adapters.gcs_workspace_adapter import GcsWorkspaceAdapter
from src.adapters.security.composite_adapter import CompositeAdapter
from src.adapters.security.regex_adapter import RegexSecurityAdapter
from src.config.environment import EnvironmentConfig
from src.domain.agent import AgentStatus
from src.domain.memory_fact import MEMORY_PREVIEW_DELIVERY
from src.domain.workspace import WorkspaceWriteMeta
from src.domain.skill import Skill, SkillFileChange, sha256_text
from src.services.file_conversion_service import FileConversionService
from src.services.memory_fact_service import MemoryFactService
from src.services.skill_service import SkillService
from src.services.workspace_service import WorkspaceService
from tests.support.fact_review_world import ReviewSessionStore
from tests.support.firestore_eval import EvalDb
from tests.support.gcs_fake import FakeGcs
from tests.support.scripted_llm import RoutedLLM, ScriptedLLM, text, tool_results, tools
from tests.support.scripted_llm import execution_context as _execution_context
from tests.support.tool_e2e import FixedProjectPrompts, smart_message, smart_rig
from tests.support.tool_fields import unused

WORKSPACE_BUCKET = "ws-bucket"
MEDIA_BUCKET = "media"
ENV = EnvironmentConfig()

# --- propose_memory_facts -----------------------------------------------------------------------------------------
FACT_PASSPORT = {"text": "User's passport expires on 2031-03-04.", "source": "passport.pdf"}
FACT_BIRTH = {"text": "User's daughter Jamie was born on 2016-09-12.", "source": "birth-certificate.pdf"}
PROPOSE = {"facts": [FACT_PASSPORT, FACT_BIRTH]}

# --- draft_skill ---------------------------------------------------------------------------------------------------
SKILL_NAME = "morning-briefing"
OLD_FILE = "references/old.md"
OLD_TEXT = "Last year's list of news sources.\n"
NEW_FILE = "references/topics.md"
NEW_TEXT = "Springfield news and the weather in Springfield.\n"
SOURCES_FILE = "references/sources.md"
SOURCES_REF = "workspace:scratch/sources.md"
SOURCES_TEXT = "The Springfield town page.\n"
DRAFT = {
    "name": SKILL_NAME,
    "description": "Use when the owner asks for the morning briefing.",
    "body": "Collect the Springfield news and summarise them in five lines.",
    "files": [
        {"path": NEW_FILE, "content": NEW_TEXT},
        {"path": SOURCES_FILE, "from_file": SOURCES_REF},
        {"path": OLD_FILE, "remove": True},
    ],
}

# --- workspace -----------------------------------------------------------------------------------------------------
SHED = "cases/garden-shed.md"                    # the bot's own case: a run of no project writes cases/, never projects/
SHED_COPY = "cases/garden-shed-copy.md"
SHED_NOTES = "references/garden-shed-notes.md"
SHED_V1 = "# Garden shed\nPlanning permission: decision expected by 2026-10-30.\n"
WS_CREATE = {"command": "create", "path": SHED, "content": SHED_V1}
WS_VIEW = {"command": "view", "path": SHED, "offset": 2, "limit": 1}
WS_STR_REPLACE = {"command": "str_replace", "path": SHED,
                  "old_str": "decision expected by 2026-10-30", "new_str": "received 2026-10-28"}
WS_COPY = {"command": "copy", "path": SHED_COPY, "source": SHED}
WS_RENAME = {"command": "rename", "path": SHED_COPY, "new_path": SHED_NOTES}
WS_HISTORY = {"command": "history", "path": SHED}
WS_RESTORE = {"command": "restore", "path": SHED, "generation": "1"}      # the generation is read from the fake at run time
WS_VIEW_VERSION = {"command": "view", "path": SHED, "generation": "1"}    # idem
WS_DELETE = {"command": "delete", "path": SHED_NOTES}
WS_TREE = {"command": "view", "path": "", "depth": 1}
WS_GREP = {"command": "grep", "path": "cases/", "pattern": "PLANNING +permission", "regex": True,
           "ignore_case": True, "context": 0}
WS_GREP_FILES = {"command": "grep", "path": "", "pattern": "planning permission", "ignore_case": True,
                 "files_only": True}
# insert after line 1 (a middle line: valid because this run's create recorded the generation), then at the end (-1)
WS_INSERT = {"command": "insert", "path": SHED, "insert_line": 1, "insert_text": "Status: waiting for the council."}
WS_INSERT_END = {"command": "insert", "path": SHED, "insert_line": -1,
                 "insert_text": "2026-10-28: planning permission received.\n"}
WORKSPACE_CALLS = [WS_CREATE, WS_VIEW, WS_STR_REPLACE, WS_COPY, WS_RENAME, WS_HISTORY, WS_RESTORE, WS_VIEW_VERSION,
                   WS_DELETE, WS_TREE, WS_GREP, WS_GREP_FILES, WS_INSERT, WS_INSERT_END]


class World:
    """The services and stores of one test: one fake database, one fake GCS (workspace + media buckets)."""

    def __init__(self) -> None:
        self.db = EvalDb()
        self.gcs = FakeGcs(buckets={WORKSPACE_BUCKET: "versioned", MEDIA_BUCKET: "plain"})
        security = CompositeAdapter([RegexSecurityAdapter()])
        self.sessions = ReviewSessionStore(self.db, "sessions")
        self.workspace_store = GcsWorkspaceAdapter(WORKSPACE_BUCKET, client=self.gcs.client())
        media = GcsFileStorageAdapter(MEDIA_BUCKET)
        media._client = self.gcs.client()
        files = FileConversionService(storage=media, workspace=self.workspace_store, access=allow_access())
        self.workspace = WorkspaceService(self.workspace_store, files)
        self.skills = SkillService(
            FirestoreSkillRepository(self.db, ENV), security,
            system_skills=[Skill(name="flight-status", description="Use when the owner asks about a flight.",
                                 body="Look the flight up and report its gate.")],
            file_conversion=files,
        )
        self.memory = MemoryFactService(FirestoreMemoryFactDraftRepository(self.db, ENV), security, self.sessions)

    def agent(self, llm: Any):
        return smart_rig(llm, session_store=self.sessions, skill_service=self.skills,
                         memory_fact_service=self.memory, workspace_service=self.workspace)

    def docs(self, collection: str) -> Dict[str, Any]:
        return self.db.collection(collection).docs


def _script_consumed(llm: Any) -> bool:
    return llm.unanswered == 0 and llm.pending() == 0


# ------------------------------------------------------------------------------------------------------ propose

async def test_proposed_facts_are_drafted_and_reach_the_session_on_save():
    world = World()
    llm = ScriptedLLM([tools(("propose_memory_facts", PROPOSE)), text("Paste the save command to confirm.")])

    response = await world.agent(llm).execute(smart_message("Remember the data from these two scans."))

    assert response.status == AgentStatus.SUCCESS
    (result_name, result), = tool_results(llm)
    assert result_name == "propose_memory_facts" and "The proposal was created" in result
    drafts = world.docs(ENV.memory_fact_drafts_collection)
    assert len(drafts) == 1
    (doc_id, draft), = drafts.items()
    user, code = doc_id.split(":")
    assert user == "u1"
    assert draft["facts"] == [FACT_PASSPORT, FACT_BIRTH]
    assert draft["origin_session_id"] == "u1:C1"
    previews = [item for item in response.delivery_items if item.type == MEMORY_PREVIEW_DELIVERY]
    assert [p.data["command"] for p in previews] == [f"$memory save {code}"]

    # The owner pastes the command in another channel: the pair still lands in the session the facts came from.
    assert await world.memory.confirm("u1", code, "u1:C2") == 2
    origin = await world.sessions.messages("u1:C1")
    assert [m.role for m in origin] == ["user", "model"]
    note = origin[0].parts[0].text
    assert FACT_PASSPORT["text"] in note and FACT_BIRTH["text"] in note
    assert "passport.pdf" in note and "birth-certificate.pdf" in note
    assert await world.sessions.messages("u1:C2") == []
    assert world.docs(ENV.memory_fact_drafts_collection) == {}
    assert _script_consumed(llm)


# ---------------------------------------------------------------------------------------------------- draft_skill

async def test_a_skill_draft_stores_name_description_body_and_every_kind_of_file_change():
    world = World()
    # The owner's current skill, with one file, saved through the service's own draft + save path.
    seed = Skill(name=SKILL_NAME, description="Use when the owner asks for news.", body="Read the news.")
    code = (await world.skills.draft("u1", seed, [SkillFileChange(path=OLD_FILE, content=OLD_TEXT)])).code
    await world.skills.save_draft("u1", "a1", code)
    assert world.docs(ENV.skill_drafts_collection) == {}
    await world.workspace_store.put("u1", "scratch/sources.md", SOURCES_TEXT.encode(), WorkspaceWriteMeta(origin="chat"), 0)
    llm = ScriptedLLM([tools(("draft_skill", DRAFT)), text("Paste the save command to activate it.")])

    response = await world.agent(llm).execute(smart_message("Make a skill of the morning briefing."))

    assert response.status == AgentStatus.SUCCESS
    (result_name, result), = tool_results(llm)
    assert result_name == "draft_skill" and "The draft was created" in result
    drafts = world.docs(ENV.skill_drafts_collection)
    assert len(drafts) == 1
    (doc_id, draft), = drafts.items()
    assert doc_id.startswith("u1:")
    assert (draft["name"], draft["description"], draft["body"]) == (DRAFT["name"], DRAFT["description"], DRAFT["body"])
    assert sorted(f["path"] for f in draft["files"]) == [SOURCES_FILE, NEW_FILE]       # the old file is gone
    by_path = {f["path"]: f for f in draft["files"]}
    assert by_path[NEW_FILE]["sha256"] == sha256_text(NEW_TEXT)
    assert by_path[SOURCES_FILE]["sha256"] == sha256_text(SOURCES_TEXT)
    staged = world.docs(f"{ENV.skill_drafts_collection}/{doc_id}/draft_files")
    assert {sha: doc["content"] for sha, doc in staged.items()} == {
        sha256_text(NEW_TEXT): NEW_TEXT, sha256_text(SOURCES_TEXT): SOURCES_TEXT}
    assert _script_consumed(llm)


# --------------------------------------------------------------------------------------------------- workspace

async def test_workspace_commands_land_in_the_bucket():
    world = World()
    key = lambda path: f"u1/{path}"           # noqa: E731 - the adapter's object key
    first_generation = lambda: str(world.gcs.versions(WORKSPACE_BUCKET, key(SHED))[0].generation)  # noqa: E731
    steps = [
        lambda: tools(("workspace", WS_CREATE)),
        lambda: tools(("workspace", WS_VIEW)),
        lambda: tools(("workspace", WS_STR_REPLACE)),
        lambda: tools(("workspace", WS_COPY)),
        lambda: tools(("workspace", WS_RENAME)),
        lambda: tools(("workspace", WS_HISTORY)),
        lambda: tools(("workspace", {**WS_RESTORE, "generation": first_generation()})),
        lambda: tools(("workspace", {**WS_VIEW_VERSION, "generation": first_generation()})),
        lambda: tools(("workspace", WS_DELETE)),
        lambda: text("The shed notes are in the workspace."),
    ]
    queue = list(steps)
    llm = RoutedLLM(lambda request: queue.pop(0)() if queue else None, pending=lambda: len(queue))

    response = await world.agent(llm).execute(smart_message("Keep the garden shed notes in the workspace."))

    assert response.status == AgentStatus.SUCCESS
    results = tool_results(llm)
    assert [name for name, _ in results] == ["workspace"] * 9
    texts = [result for _, result in results]
    created, viewed, replaced, copied, renamed, history, restored, version_view, deleted = texts
    assert created.startswith(f"created workspace:{SHED}")
    assert "Planning permission" in viewed and "# Garden shed" not in viewed        # offset 2, limit 1: the second line only
    assert replaced.startswith(f"replaced in workspace:{SHED}")
    assert copied.startswith(f"copied {SHED} to workspace:{SHED_COPY}")
    assert renamed.startswith(f"renamed workspace:{SHED_COPY} to workspace:{SHED_NOTES}")
    versions = world.gcs.versions(WORKSPACE_BUCKET, key(SHED))
    assert len(versions) == 3
    assert str(versions[0].generation) in history
    assert restored.startswith(f"restored generation {versions[0].generation} as generation {versions[2].generation}")
    assert "decision expected by 2026-10-30" in version_view
    assert f"version {versions[0].generation}, not current" in version_view   # the live text equals v1 after restore
    assert deleted.startswith(f"deleted workspace:{SHED_NOTES}")

    # What the bucket holds: the restored text is live again, the history keeps all three, nothing is left under
    # the other two paths, and every write carries the chat origin.
    assert versions[0].data.decode() == SHED_V1
    assert "received 2026-10-28" in versions[1].data.decode()
    assert world.gcs.live(WORKSPACE_BUCKET, key(SHED)).data.decode() == SHED_V1
    assert world.gcs.live(WORKSPACE_BUCKET, key(SHED)).metadata["restored_from"] == str(versions[0].generation)
    assert world.gcs.live(WORKSPACE_BUCKET, key(SHED_NOTES)) is None
    assert world.gcs.live(WORKSPACE_BUCKET, key(SHED_COPY)) is None
    assert world.gcs.names(WORKSPACE_BUCKET) == [key(SHED)]
    written = [v for path in (SHED, SHED_COPY, SHED_NOTES) for v in world.gcs.versions(WORKSPACE_BUCKET, key(path))]
    assert len(written) == 5 and {v.metadata["origin"] for v in written} == {"chat"}
    assert _script_consumed(llm)


async def test_workspace_insert_lands_lines_where_insert_line_says():
    world = World()
    key = f"u1/{SHED}"
    llm = ScriptedLLM([tools(("workspace", WS_CREATE)), tools(("workspace", WS_INSERT)),
                       tools(("workspace", WS_INSERT_END)), text("The shed log has the new entries.")])

    response = await world.agent(llm).execute(smart_message("Log the garden shed news in the workspace."))

    assert response.status == AgentStatus.SUCCESS
    results = tool_results(llm)
    assert [name for name, _ in results] == ["workspace"] * 3
    created, inserted, appended = [result for _, result in results]
    assert created.startswith(f"created workspace:{SHED}")
    versions = world.gcs.versions(WORKSPACE_BUCKET, key)
    assert len(versions) == 3
    assert inserted == (f"inserted 1 line at line 2 of workspace:{SHED} · generation {versions[1].generation} · "
                        "file now 3 lines · 101 B\n"
                        "     1\t# Garden shed\n"
                        "     2\tStatus: waiting for the council.\n"
                        "     3\tPlanning permission: decision expected by 2026-10-30.")
    assert appended == (f"inserted 1 line at line 4 of workspace:{SHED} · generation {versions[2].generation} · "
                        "file now 4 lines · 143 B\n"
                        "     3\tPlanning permission: decision expected by 2026-10-30.\n"
                        "     4\t2026-10-28: planning permission received.")
    # What the bucket holds: insert_text after line 1, then after the last line; nothing glued, no blank line.
    assert versions[1].data.decode() == (
        "# Garden shed\nStatus: waiting for the council.\nPlanning permission: decision expected by 2026-10-30.\n")
    assert world.gcs.live(WORKSPACE_BUCKET, key).data.decode() == (
        "# Garden shed\nStatus: waiting for the council.\nPlanning permission: decision expected by 2026-10-30.\n"
        "2026-10-28: planning permission received.\n")
    assert {v.metadata["origin"] for v in versions} == {"chat"}
    assert _script_consumed(llm)


async def test_workspace_tree_and_grep_read_the_bucket_and_write_nothing():
    world = World()
    await world.workspace_store.put("u1", SHED, SHED_V1.encode(), WorkspaceWriteMeta(origin="chat"), 0)
    await world.workspace_store.put("u1", "references/a.md", b"Nothing about it here.\n", WorkspaceWriteMeta(origin="chat"), 0)
    await world.workspace_store.put("u1", "projects/trips/a/b/c.md", b"x\n", WorkspaceWriteMeta(origin="chat"), 0)
    before = world.gcs.names(WORKSPACE_BUCKET)
    steps = [tools(("workspace", WS_TREE)), tools(("workspace", WS_GREP)), tools(("workspace", WS_GREP_FILES)),
             text("The shed file mentions it.")]
    llm = ScriptedLLM(steps)

    response = await world.agent(llm).execute(smart_message("Where did I write about the planning permission?"))

    assert response.status == AgentStatus.SUCCESS
    results = tool_results(llm)
    assert [name for name, _ in results] == ["workspace"] * 3
    tree, found, listed = [result for _, result in results]
    assert "projects/" in tree and "deeper folders are collapsed" in tree and "c.md" not in tree   # depth 1
    assert "Planning permission" in found and "a.md" not in found                            # regex, ignore_case, context 0
    assert SHED in listed and "Planning permission" not in listed                             # files_only: counts, no lines
    assert world.gcs.names(WORKSPACE_BUCKET) == before                                       # read-only commands
    assert _script_consumed(llm)


# ------------------------------------------------------------------------------------------------ declared fields

def test_the_scripted_calls_use_every_declared_field():
    assert unused("smart_local", "propose_memory_facts", [PROPOSE]) == []
    assert unused("smart_local", "draft_skill", [DRAFT]) == []
    assert unused("smart_local", "workspace", WORKSPACE_CALLS) == []


# --- project mode: this turn's tool activity comes back in the response metadata (PROJECT_CHANNELS_RFC §5.2) -----

class _OneSkill:
    async def list_skills(self, user_id, project_type=None):
        return [Skill(name="demo-skill", description="Use for the demo.", body="1. Do the demo.", version=1)]


async def test_a_project_turn_returns_its_tool_activity_in_the_metadata():
    llm = ScriptedLLM([tools(("use_skill", {"name": "demo-skill"})), text("done")])
    rig = smart_rig(llm, skill_service=_OneSkill(), project_prompts=FixedProjectPrompts())

    response = await rig.execute(smart_message("go on", history_session_id="project:u1:demo-project",
                                               history_window="full"))

    activity = response.metadata["tool_activity"]
    assert 'Tool call: use_skill({"name": "demo-skill"})' in activity
    assert "Tool result: " in activity and "1. Do the demo." in activity
    assert "go on" not in activity  # only the tool parts, never the user's text
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_calls_sent_beside_the_reply_are_in_the_tool_activity_with_their_results():
    llm = ScriptedLLM([tools(("use_skill", {"name": "demo-skill"}), ("deliver_response", {"response": "done"}))])
    rig = smart_rig(llm, skill_service=_OneSkill(), project_prompts=FixedProjectPrompts())

    response = await rig.execute(smart_message("go on", history_session_id="project:u1:demo-project",
                                               history_window="full"))

    activity = response.metadata["tool_activity"]
    assert response.result.text == "done"
    assert 'Tool call: use_skill({"name": "demo-skill"})' in activity and "1. Do the demo." in activity
    assert "deliver_response" not in activity   # the reply is the answer, never a call of the record
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_refused_call_beside_the_reply_gets_one_repair_round_and_both_refusals_are_recorded():
    refused = ("use_skill", {"name": "no-such-skill"})
    llm = ScriptedLLM([tools(refused, ("deliver_response", {"response": "first"})),
                       tools(refused, ("deliver_response", {"response": "second"}))])
    rig = smart_rig(llm, skill_service=_OneSkill(), project_prompts=FixedProjectPrompts())

    response = await rig.execute(smart_message("go on", history_session_id="project:u1:demo-project",
                                               history_window="full"))

    # One repair round, then the reply returns even though the call was refused again.
    assert response.result.text == "second" and len(llm.requests) == 2
    held = [result for name, result in tool_results(llm) if name == "deliver_response"]
    assert len(held) == 1 and held[0].startswith("Tool note: this reply was not sent")
    activity = response.metadata["tool_activity"]
    assert activity.count('Tool call: use_skill({"name": "no-such-skill"})') == 2
    assert activity.count("Tool result: Tool note: No skill named 'no-such-skill'") == 2
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_repair_round_that_fails_ends_the_turn_with_the_held_reply_and_never_rotates():
    from src.domain.exceptions import LLMError, TranscriptLockedError
    refused = ("use_skill", {"name": "no-such-skill"})
    first = tools(refused, ("deliver_response", {"response": "first"}))

    def handler(request):
        if len(llm.requests) == 1:
            return first
        return TranscriptLockedError(provider_name="stub", cause=LLMError("529 overloaded"), turn=2)
    llm = RoutedLLM(handler)
    rig = smart_rig(llm, skill_service=_OneSkill(), project_prompts=FixedProjectPrompts())

    response = await rig.execute(smart_message("go on", history_session_id="project:u1:demo-project",
                                               history_window="full"))

    # The held draft is the answer: no provider rotation re-ran the turn (that would start again from the first call).
    assert response.status == AgentStatus.SUCCESS and response.result.text == "first"
    first_calls = [r for r in llm.requests if not any(p.tool_response for m in r.messages for p in m.parts)]
    assert len(first_calls) == 1
    assert "Tool result: Tool note: No skill named 'no-such-skill'" in response.metadata["tool_activity"]


async def test_a_project_turn_with_no_tool_returns_an_empty_activity():
    llm = ScriptedLLM([text("done")])

    response = await smart_rig(llm).execute(smart_message("go on", history_window="full"))

    assert response.metadata["tool_activity"] == ""


async def test_an_ordinary_turn_returns_no_tool_activity():
    llm = ScriptedLLM([tools(("use_skill", {"name": "demo-skill"})), text("done")])

    response = await smart_rig(llm, skill_service=_OneSkill()).execute(smart_message("go on"))

    assert "tool_activity" not in response.metadata


async def test_a_project_turn_reports_the_last_calls_whole_prompt_size():
    from src.domain.llm import UsageMetadata
    from src.domain.project_turn_keys import LAST_PROMPT_TOKENS_METADATA_KEY
    first = tools(("use_skill", {"name": "demo-skill"})).model_copy(update={"usage_metadata": UsageMetadata(
        prompt_tokens=500, cache_read_tokens=90_000, cache_creation_tokens=4000)})
    last = text("done").model_copy(update={"usage_metadata": UsageMetadata(
        prompt_tokens=700, cache_read_tokens=150_000, cache_creation_tokens=300)})
    llm = ScriptedLLM([first, last])

    response = await smart_rig(llm, skill_service=_OneSkill(), project_prompts=FixedProjectPrompts()).execute(
        smart_message("go on", history_session_id="project:u1:demo-project", history_window="full"))

    assert response.metadata[LAST_PROMPT_TOKENS_METADATA_KEY] == 151_000
    assert llm.unanswered == 0 and llm.pending() == 0


# --- propose_project_text (decision project_owner_texts_by_draft.md) ----------------------------------------------

PROJECT_BRIEF_TEXT = "Purpose: plan the community garden.\nDone when: the plan is approved.\nOut of scope: the shed."
PROJECT_TEXT_CALL = {"target": "brief", "text": PROJECT_BRIEF_TEXT, "reason": "You set the purpose today."}
GARDEN_CONTEXT = {"history_session_id": "project:u1:garden-plan", "history_window": "full"}


async def _text_world(kit_db):
    from tests.support.project_text_world import World as TextWorld
    world = TextWorld(kit_db)
    await world.create()
    return world


def _offered(request) -> bool:
    return any(t.get("name") == "propose_project_text" for t in (request.tools or []))


async def test_a_proposed_brief_is_stored_as_a_draft_and_delivered_and_the_owners_save_writes_it(kit_db):
    from src.domain.project_draft_receipt import PROJECT_DRAFT_DELIVERY
    from tests.support.project_text_world import STATE
    world = await _text_world(kit_db)
    llm = ScriptedLLM([tools(("propose_project_text", PROJECT_TEXT_CALL)), text("Press Save to keep it.")])

    response = await smart_rig(llm, project_prompts=world.prompts, project_texts=world.texts).execute(
        smart_message("the garden plan is for the community", **GARDEN_CONTEXT))

    assert response.status == AgentStatus.SUCCESS
    stored = world.stored_drafts()["u1:ab12"]
    assert (stored["kind"], stored["payload"]["text"], stored["reason"], stored["origin"], stored["slug"],
            stored["payload"]["heading"]) == ("brief", PROJECT_BRIEF_TEXT, "You set the purpose today.", "model", "garden-plan", "Brief")
    [item] = [i for i in response.delivery_items if i.type == PROJECT_DRAFT_DELIVERY]
    assert (item.data["code"], item.data["text"], item.data["kind"]) == ("ab12", PROJECT_BRIEF_TEXT, "brief")
    [(name, result)] = tool_results(llm)
    assert name == "propose_project_text" and (
        "posted to the owner right after your answer, as a file with your reason and a Save button" in str(result))
    assert "Nothing has changed yet" in str(result)
    assert "Purpose: plan the community garden." not in world.live(STATE)       # nothing written yet

    from src.domain.project import PendingFold, SessionCut
    from tests.support.project_text_world import T0
    before = (await world.prompts.load("u1", "garden-plan")).block
    await world.saves.save("u1", "ab12")
    assert "Purpose: plan the community garden." in world.live(STATE)
    project = await world.prompts.load("u1", "garden-plan")
    assert project.block is before and "Purpose: plan the community garden." not in project.block   # held to the fold
    assert await world.store.save_pending_fold("u1", "garden-plan", PendingFold(
        fold_id="fold-0", generation=0, active_from_seq=1, kept_seqs=[], output={}, stored_at=T0)) is not None
    assert await world.store.commit_cut("u1", "garden-plan", SessionCut(
        fold_id="fold-0", expected_generation=0, active_from_seq=1, kept_seqs=[], state_snapshot=world.live(STATE)))
    assert "Purpose: plan the community garden." in (await world.prompts.load("u1", "garden-plan")).block
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_rejected_proposal_comes_back_to_the_model_and_nothing_is_stored(kit_db):
    world = await _text_world(kit_db)
    bad = {"target": "brief", "text": "Purpose: x\n## Focus\ny", "reason": "r"}
    llm = ScriptedLLM([tools(("propose_project_text", bad), ("propose_project_text", {"target": "plan"})),
                       text("I could not draft it.")])

    response = await smart_rig(llm, project_prompts=world.prompts, project_texts=world.texts).execute(
        smart_message("go on", **GARDEN_CONTEXT))

    results = [str(r) for _, r in tool_results(llm)]
    assert "draft rejected" in results[0] and "starts with '## '" in results[0]
    assert "draft rejected" in results[1] and "target must be 'brief' or 'rules'" in results[1]
    assert world.stored_drafts() == {} and response.delivery_items == []
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_draft_store_failure_comes_back_as_a_tool_note(kit_db, monkeypatch):
    world = await _text_world(kit_db)

    async def down(*args, **kwargs):
        raise RuntimeError("store down")
    monkeypatch.setattr(world.texts, "draft", down)
    llm = ScriptedLLM([tools(("propose_project_text", PROJECT_TEXT_CALL)), text("Not now.")])

    await smart_rig(llm, project_prompts=world.prompts, project_texts=world.texts).execute(
        smart_message("go on", **GARDEN_CONTEXT))

    assert [str(r) for _, r in tool_results(llm)] == ["Tool note: the draft could not be stored."]
    assert llm.unanswered == 0 and llm.pending() == 0


def _declaration(request) -> dict:
    [tool] = [t for t in request.tools if t.get("name") == "propose_project_text"]
    return tool


async def test_the_tool_is_offered_on_every_project_run_and_only_there(kit_db):
    # One prefix per project generation (PROJECT_CHANNELS_RFC §5.3): a project run without the owner declares the
    # tool exactly as the owner's turn does; outside a project, or with no texts service, it is never offered.
    world = await _text_world(kit_db)
    requests = []
    for message, offered in ((smart_message("go on", **GARDEN_CONTEXT), True),
                             (smart_message("go on", interactive=False, **GARDEN_CONTEXT), True),
                             (smart_message("go on"), False)):
        llm = ScriptedLLM([text("done")])
        await smart_rig(llm, project_prompts=world.prompts, project_texts=world.texts).execute(message)
        assert _offered(llm.requests[0]) is offered
        requests.append(llm.requests[0])
    assert _declaration(requests[1]) == _declaration(requests[0])
    llm = ScriptedLLM([text("done")])
    await smart_rig(llm, project_prompts=world.prompts).execute(smart_message("go on", **GARDEN_CONTEXT))
    assert not _offered(llm.requests[0])


async def test_a_project_run_without_the_owner_is_refused_and_drafts_nothing(kit_db):
    # The tool the old gate withheld from a run with no owner in it is refused at execution: a code-written
    # `Tool error:`, nothing stored and nothing delivered.
    world = await _text_world(kit_db)
    llm = ScriptedLLM([tools(("propose_project_text", PROJECT_TEXT_CALL)), text("Noted for the owner.")])

    response = await smart_rig(llm, project_prompts=world.prompts, project_texts=world.texts).execute(
        smart_message("go on", interactive=False, **GARDEN_CONTEXT))

    [(name, result)] = tool_results(llm)
    assert name == "propose_project_text"
    assert str(result).startswith("Tool error: propose_project_text works only in a turn the owner is in")
    assert world.stored_drafts() == {} and response.delivery_items == []
    assert llm.unanswered == 0 and llm.pending() == 0


def test_the_scripted_project_text_call_uses_every_declared_field():
    assert unused("smart_local", "propose_project_text", [PROJECT_TEXT_CALL]) == []
