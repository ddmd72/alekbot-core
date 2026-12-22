"""The record tools' writes (decision project_catalogue_tool.md): `WorkspaceService.catalogue_record` builds a record's
line in code and writes the registry under the generation it read, re-reading once on a conflict; a run that declares a
record tool has its workspace writes to that registry refused; a delete of a project file takes the file's catalogue
records with it. Over the real `ProjectRegistryGuard`, the shipped packages and an in-memory workspace store."""
from datetime import date

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.project import AttachedModule, ProjectExecutionSetting
from src.domain.project_catalogue_texts import CATALOGUE_TOOL, LEARNING_TOOL
from src.domain.run_project import run_project_scope
from src.domain.user import PerformanceTier
from src.domain.workspace import WorkspaceCall
from src.services.project_registry_guard import ProjectRegistryGuard
from src.services.project_session_service import ProjectSessionService
from src.services.workspace_service import WorkspaceService
from tests.support.firestore_eval import EvalDb
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
SLUG = "garden-shed"
TODAY = date(2026, 12, 8)
MATERIALS = f"projects/{SLUG}/materials.md"
REVIEW = f"projects/{SLUG}/review.md"
MISTAKES = f"projects/{SLUG}/mistakes.md"
LOG = f"projects/{SLUG}/log.md"
FELT_FILE = f"projects/{SLUG}/materials/felt-quote.md"
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
HEAD = "# MA<n> · name · aliases · ref · use · description · status · first_seen · last_updated · provenance\n"
FELT = (f"MA1 · Roofing felt quote · - · workspace:{FELT_FILE} · price the roof · - · active · 2026-12-01 · 2026-12-01 "
        "· owner")
ADD_FELT = {"kind": "materials", "op": "add", "name": "Roofing felt quote", "ref": f"workspace:{FELT_FILE}",
            "use": "price the roof"}


class World:
    def __init__(self) -> None:
        self.projects = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.sessions = ProjectSessionService(self.projects, draw_key=lambda: "amber-falcon-river")
        self.store = InMemoryWorkspaceStore()
        self.guard = ProjectRegistryGuard(self.projects, load_project_packages(PROJECT_PACKAGES_ROOT))
        self.service = WorkspaceService(self.store, registry_ledger=self.guard.ledger_for,
                                        registry_template=self.guard.catalogues)

    def call(self, origin: str = "chat", tools=frozenset({CATALOGUE_TOOL, LEARNING_TOOL})) -> WorkspaceCall:
        return WorkspaceCall(user_id=USER, origin=origin, fire_key=None, record_tools=frozenset(tools))

    async def record(self, tool: str, args: dict, origin: str = "chat"):
        return await self.service.catalogue_record(self.call(origin), SLUG, tool, args, TODAY)

    async def run(self, command: str, args: dict, tools=frozenset({CATALOGUE_TOOL, LEARNING_TOOL})):
        with run_project_scope(SLUG):
            return await self.service.run(self.call(tools=tools), command, args)


@pytest.fixture
async def world():
    w = World()
    await w.sessions.create_project(USER, SLUG, "goal", SETTING, modules=[
        AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use"]}),
        AttachedModule(name="learning")])
    return w


class TestTheGuard:
    async def test_the_projects_template_holds_its_catalogues_and_learnings_files(self, world):
        template = await world.guard.catalogues(USER, SLUG)
        assert [r.path for r in template.registries()] == ["materials.md", "review.md", "mistakes.md"]
        assert await world.guard.catalogues(USER, "other-project") is None

    async def test_a_subprojects_state_file_is_no_registry_of_the_family(self, world):
        # A subproject's file is a fold-owned state file; a part has no registries of its own (the family's are the
        # project's), so no record tool writes it and no registry check reads it.
        for path in (f"projects/{SLUG}/subprojects/s1.md", f"projects/{SLUG}/subprojects/closed.md"):
            assert await world.guard.ledger_for(USER, path) is None


class TestARecordWrite:
    async def test_an_add_writes_the_line_code_built_stamped_with_the_runs_origin(self, world):
        world.store.seed(USER, MATERIALS, HEAD)
        world.store.seed(USER, FELT_FILE, "Felt: 10 m², black.")
        r = await world.record(CATALOGUE_TOOL, ADD_FELT, origin="background:external_task_deliver")
        assert not r.failed, r.text
        line = (f"MA1 · Roofing felt quote · - · workspace:{FELT_FILE} · price the roof · - · active · 2026-12-08 · "
                "2026-12-08 · worker")
        assert r.text == f"Tool note: added MA1 to materials.md, now: {line}"
        assert world.store.live_text(USER, MATERIALS) == HEAD + line + "\n"
        written = world.store.versions_of(USER, MATERIALS)[-1]
        assert written.origin == "background:external_task_deliver" and r.generations == {MATERIALS: written.generation}

    async def test_a_registry_not_yet_written_is_created(self, world):
        r = await world.record(LEARNING_TOOL, {"kind": "review", "op": "add", "item": "Shed roof pitch",
                                               "key_idea": "felt needs a slope"})
        assert not r.failed, r.text
        assert world.store.live_text(USER, REVIEW) == "Q1 · Shed roof pitch · felt needs a slope · - · 1 · 2026-12-08 · - · - · 0\n"

    async def test_the_next_id_skips_an_id_the_log_holds_as_quarantined(self, world):
        world.store.seed(USER, LOG, "- 2026-12-02 [quarantined] mistakes.md: M4 · a line code moved out\n")
        r = await world.record(LEARNING_TOOL, {"kind": "mistakes", "op": "add", "what": "Cut the felt short",
                                               "cause": "careless"})
        assert r.text.startswith("Tool note: added M5 to mistakes.md")

    async def test_a_workspace_ref_to_no_file_of_the_folder_is_refused_and_nothing_is_written(self, world):
        world.store.seed(USER, MATERIALS, HEAD)
        r = await world.record(CATALOGUE_TOOL, ADD_FELT)
        assert r.failed and f"workspace:{FELT_FILE} names no file of this project's folder" in r.text
        assert world.store.live_text(USER, MATERIALS) == HEAD

    async def test_a_write_that_lost_the_race_is_rebuilt_on_the_new_text_and_written_once(self, world):
        world.store.seed(USER, MATERIALS, HEAD)
        world.store.seed(USER, FELT_FILE, "Felt: 10 m², black.")
        world.store.before_put.append(lambda: world.store.seed(USER, MATERIALS, HEAD + FELT + "\n"))
        r = await world.record(CATALOGUE_TOOL, {"kind": "materials", "op": "add", "name": "Shed door hinge"})
        assert not r.failed, r.text
        text = world.store.live_text(USER, MATERIALS)
        assert text.startswith(HEAD + FELT + "\nMA2 · Shed door hinge · ")   # the other write kept, the next id taken

    async def test_two_lost_races_answer_that_nothing_was_written(self, world):
        world.store.seed(USER, MATERIALS, HEAD)
        world.store.before_put.extend([lambda: world.store.seed(USER, MATERIALS, HEAD + "\n"),
                                       lambda: world.store.seed(USER, MATERIALS, HEAD + "\n\n")])
        r = await world.record(CATALOGUE_TOOL, {"kind": "materials", "op": "add", "name": "Shed door hinge"})
        assert r.failed and r.text.startswith("Tool note: nothing was written: the project's files could not be")

    async def test_a_kind_the_project_does_not_keep_is_refused(self, world):
        r = await world.record(CATALOGUE_TOOL, {"kind": "suppliers", "op": "add", "name": "Example Hardware Co."})
        assert r.failed and "this project keeps no 'suppliers' here; its kinds are materials" in r.text

    async def test_a_project_that_does_not_exist_is_refused(self, world):
        r = await world.service.catalogue_record(world.call(), "other-project", CATALOGUE_TOOL, ADD_FELT, TODAY)
        assert r.failed and "this project keeps no file this tool writes" in r.text

    async def test_a_store_failure_is_a_result_never_a_raise(self, world):
        world.store.fail_next["read"] = [RuntimeError("down")]
        r = await world.record(CATALOGUE_TOOL, ADD_FELT)
        assert r.failed and "could not be written right now" in r.text


class TestTheWorkspaceToolOnARegistry:
    @pytest.mark.parametrize("path, tool", [(MATERIALS, CATALOGUE_TOOL), (REVIEW, LEARNING_TOOL),
                                            (MISTAKES, LEARNING_TOOL)])
    @pytest.mark.parametrize("command, args", [
        ("create", {"content": "x\n"}), ("str_replace", {"old_str": "#", "new_str": "##"}),
        ("insert", {"insert_line": -1, "insert_text": "x"}),
    ])
    async def test_a_write_to_a_registry_the_run_has_a_tool_for_is_refused_with_a_pointer(self, world, path, tool,
                                                                                         command, args):
        world.store.seed(USER, path, "# head\n")
        r = await world.run(command, {"path": path, **args})
        assert r.failed and r.text.startswith(f"Tool note: nothing was written: {path} is a project registry")
        assert f"use {tool} to add or change a record" in r.text
        assert world.store.live_text(USER, path) == "# head\n"

    async def test_without_the_tool_in_the_run_a_well_formed_line_is_written_as_before(self, world):
        line = "Q1 · Shed roof pitch · - · - · 1 · 2026-12-02 · - · - · 0"
        world.store.seed(USER, REVIEW, "# head\n")
        r = await world.run("insert", {"path": REVIEW, "insert_line": -1, "insert_text": line}, tools=frozenset())
        assert not r.failed, r.text


class TestADelete:
    async def test_a_deleted_file_takes_its_catalogue_record_with_it(self, world):
        other = FELT.replace("MA1 · Roofing felt quote", "MA2 · Shed plan").replace(f"workspace:{FELT_FILE}",
                                                                                    "drive:dr1:abc")
        world.store.seed(USER, MATERIALS, HEAD + FELT + "\n" + other + "\n")
        world.store.seed(USER, FELT_FILE, "Felt: 10 m², black.")
        r = await world.run("delete", {"path": FELT_FILE})
        assert not r.failed, r.text
        assert "its record MA1 in materials.md went with it" in r.text
        assert world.store.live_text(USER, MATERIALS) == HEAD + other + "\n"
        assert world.store.versions_of(USER, MATERIALS)[-1].origin == "chat"
        assert r.generations[FELT_FILE] is None and r.generations[MATERIALS] > 0

    async def test_a_file_no_record_names_leaves_the_catalogue_alone(self, world):
        world.store.seed(USER, MATERIALS, HEAD + FELT + "\n")
        world.store.seed(USER, f"projects/{SLUG}/materials/notes-draft.md", "draft")
        before = world.store.versions_of(USER, MATERIALS)
        r = await world.run("delete", {"path": f"projects/{SLUG}/materials/notes-draft.md"})
        assert not r.failed and "went with it" not in r.text
        assert world.store.versions_of(USER, MATERIALS) == before

    async def test_a_record_that_cannot_be_removed_is_said_and_the_delete_stands(self, world):
        world.store.seed(USER, MATERIALS, HEAD + FELT + "\n")
        world.store.seed(USER, FELT_FILE, "Felt: 10 m², black.")
        world.store.fail_next["put"] = [RuntimeError("down")]
        r = await world.run("delete", {"path": FELT_FILE})
        assert not r.failed
        assert "its record in materials.md could not be removed right now" in r.text
        assert world.store.live_text(USER, FELT_FILE) is None



# --- a Learning project's learner_record (its own tool, owner decision R7) --------------------------------------------

LEARNING_SLUG = "vokabeln"
WORDS_FILE = f"projects/{LEARNING_SLUG}/words.md"


@pytest.fixture
async def learner():
    w = World()
    await w.sessions.create_project(USER, LEARNING_SLUG, "learning", SETTING)
    return w


class TestTheLearnerRecord:
    async def _record(self, world, args: dict, today: date = TODAY):
        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(tools={LEARNER_RECORD_TOOL})
        return await world.service.catalogue_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, today)

    async def test_a_word_and_its_result_are_written_by_kind_and_the_workspace_may_not_write_the_file(self, learner):
        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        added = await self._record(learner, {"kind": "word", "op": "add", "word": "das Haus", "meaning": "the house"})
        assert not added.failed, added.text
        passed = await self._record(learner, {"kind": "word", "op": "update", "id": "W1", "result": "pass"})
        # the words now carry `measure` (after `use`) and the code-owned `parked_until` and `dropped` (both empty here)
        assert not passed.failed and "W1 · das Haus · the house · - · - · 2026-12-08 · 1 · 2026-12-09 · - · 0 · " \
            "2026-12-08 pass · - · -" in learner.store.live_text(USER, WORDS_FILE)
        again = await self._record(learner, {"kind": "word", "op": "update", "id": "W1", "result": "fail"})
        assert again.failed and "already has today's result, pass" in again.text
        with run_project_scope(LEARNING_SLUG):
            written = await learner.service.run(learner.call(tools={LEARNER_RECORD_TOOL}), "create",
                                                {"path": WORDS_FILE, "file_text": "W1 · x\n"})
        assert written.failed and "learner_record" in written.text

    async def test_due_today_answers_with_the_round_computed_now_and_writes_nothing(self, learner):
        for word in ("das Haus", "der Tisch"):
            await self._record(learner, {"kind": "word", "op": "add", "word": word})
        versions = len(learner.store.versions_of(USER, WORDS_FILE))
        due = await self._record(learner, {"op": "due_today"})
        assert not due.failed and due.text.splitlines() == [
            "Tool note: 2 words are due on 2026-12-08, the most overdue first.",
            "W1 · das Haus · word to meaning", "W2 · der Tisch · word to meaning"]   # each word's asking direction
        assert len(learner.store.versions_of(USER, WORDS_FILE)) == versions

    async def test_an_unknown_kind_names_the_two(self, learner):
        # the journal and profile kinds left with the old ledgers (COACHING_PLATFORM_RFC §6.3 P5b2)
        r = await self._record(learner, {"kind": "words", "op": "add", "word": "das Haus"})
        assert r.failed and "its kinds are word, block" in r.text


class TestTheTopicMap:
    """A word that names a block is checked against the project's topics.md, read from the store; the lesson cap counts
    the words written there; a call review run's word is a call's; `topic_map` answers from both files and writes
    nothing."""

    async def _record(self, world, args: dict, origin: str = "chat"):
        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(origin=origin, tools={LEARNER_RECORD_TOOL})
        return await world.service.catalogue_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

    async def test_a_lesson_is_capped_from_the_stored_files_and_the_map_is_computed_from_them(self, learner):
        block = await self._record(learner, {"kind": "block", "op": "add", "topic": "Topic one", "name": "Block one"})
        assert not block.failed, block.text
        for n in (1, 2, 3):
            added = await self._record(learner, {"kind": "word", "op": "add", "word": f"phrase {n}", "block": "B1"})
            assert not added.failed, added.text
        fourth = await self._record(learner, {"kind": "word", "op": "add", "word": "phrase 4", "block": "B1"})
        assert fourth.failed and "B1 already has three new phrases today" in fourth.text
        unknown = await self._record(learner, {"kind": "word", "op": "add", "word": "phrase 5", "block": "B2"})
        assert unknown.failed and "B2 is not a block of topics.md" in unknown.text
        from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
        call = await self._record(learner, {"kind": "word", "op": "add", "word": "phrase 6", "block": "B1"},
                                  origin=TUTOR_CALL_RUN_ORIGIN)
        assert not call.failed and call.text.endswith(" · B1 · call")
        versions = len(learner.store.versions_of(USER, WORDS_FILE))
        answer = await self._record(learner, {"op": "topic_map"})
        assert not answer.failed and answer.text.splitlines() == [
            "Tool note: 1 topics.", "Topic one:", "B1 Block one · in progress · 0/4 hold · plan open",
            "latest lesson: B1 on 2026-12-08 (closed): W1 phrase 1 (due today); W2 phrase 2 (due today); "
            "W3 phrase 3 (due today)"]
        assert len(learner.store.versions_of(USER, WORDS_FILE)) == versions


class TestThePhraseSheet:
    """`send_sheet` renders the sheet from words.md as stored and returns it as the reply's file item and writes nothing
    (the lesson's journal row left with the journal, COACHING_PLATFORM_RFC §6.3 P5b2); nothing to send is a failed note
    with no item and nothing written."""

    JOURNAL_FILE = f"projects/{LEARNING_SLUG}/journal.md"

    async def _record(self, world, args: dict):
        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(tools={LEARNER_RECORD_TOOL})
        return await world.service.catalogue_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

    async def _lesson(self, world) -> None:
        assert not (await self._record(world, {"kind": "block", "op": "add", "topic": "Topic one",
                                               "name": "Block one"})).failed
        for n in (1, 2, 3):
            added = await self._record(world, {"kind": "word", "op": "add", "word": f"phrase {n}",
                                               "meaning": f"meaning {n}", "block": "B1"})
            assert not added.failed, added.text

    async def test_a_lesson_sheet_is_the_reply_file_and_writes_nothing_however_often_it_is_sent(self, learner):
        await self._lesson(learner)
        sent = await self._record(learner, {"op": "send_sheet", "scope": "lesson"})
        assert not sent.failed and "The lesson of B1 on 2026-12-08 is closed" in sent.text
        [item] = sent.delivery_items
        assert item.type == "rich_content" and item.data["content_type"] == "file"
        assert item.data["data"]["content"] == "\n".join([
            "# Topic one · Block one · 2026-12-08", "", "phrase 1", "meaning 1", "", "phrase 2", "meaning 2", "",
            "phrase 3", "meaning 3", ""])
        assert sent.generations == {} and not learner.store.versions_of(USER, self.JOURNAL_FILE)
        again = await self._record(learner, {"op": "send_sheet", "scope": "lesson"})
        assert not again.failed and len(again.delivery_items) == 1 and again.generations == {}

    async def test_a_block_sheet_writes_no_journal_row_and_an_empty_one_attaches_nothing(self, learner):
        await self._lesson(learner)
        block = await self._record(learner, {"op": "send_sheet", "scope": "block", "block": "B1"})
        assert not block.failed and len(block.delivery_items) == 1 and block.generations == {}
        assert not learner.store.versions_of(USER, self.JOURNAL_FILE)
        assert not (await self._record(learner, {"kind": "block", "op": "add", "topic": "Topic one",
                                                 "name": "Block two"})).failed
        empty = await self._record(learner, {"op": "send_sheet", "scope": "block", "block": "B2"})
        from src.domain.coaching_types.learning.learner_record_texts import SHEET_EMPTY
        assert not empty.failed and empty.text == SHEET_EMPTY
        assert empty.delivery_items == ()


class TestTheSheetOnlyOnAChatTurn:
    """`send_sheet` goes out only on the owner's chat turn (run origin `chat`), the one run whose reply items the chat
    handler delivers; on any other run it is a `Tool error:` with no file and no lesson row. Once a lesson's sheet is
    sent, topic_map shows that lesson closed, read from code's journal row."""

    JOURNAL_FILE = f"projects/{LEARNING_SLUG}/journal.md"

    async def _record(self, world, args: dict, origin: str = "chat"):
        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(origin=origin, tools={LEARNER_RECORD_TOOL})
        return await world.service.catalogue_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

    async def _lesson(self, world) -> None:
        assert not (await self._record(world, {"kind": "block", "op": "add", "topic": "Topic one",
                                               "name": "Block one"})).failed
        for n in (1, 2):
            assert not (await self._record(world, {"kind": "word", "op": "add", "word": f"phrase {n}",
                                                   "meaning": f"meaning {n}", "block": "B1"})).failed

    @pytest.mark.parametrize("origin", ["background:tutor_call", "background:learning_clock", "voice:send_to_chat"])
    async def test_a_sheet_on_a_run_no_chat_handler_delivers_is_a_tool_error_with_no_file_and_no_row(self, learner,
                                                                                                   origin):
        from src.domain.coaching_types.learning.learner_record_texts import SHEET_NOT_IN_CHAT
        await self._lesson(learner)
        refused = await self._record(learner, {"op": "send_sheet", "scope": "lesson"}, origin=origin)
        assert refused.failed and refused.text == SHEET_NOT_IN_CHAT and refused.text.startswith("Tool error:")
        assert refused.delivery_items == () and not learner.store.versions_of(USER, self.JOURNAL_FILE)

    async def test_on_a_chat_turn_the_sheet_goes_out_and_topic_map_shows_the_lesson_closed(self, learner):
        await self._lesson(learner)
        # no lesson is held open since the session record left (COACHING_PLATFORM_RFC §6.3 P5b1): closed before too
        before = await self._record(learner, {"op": "topic_map"})
        assert before.text.splitlines()[-1] == (
            "latest lesson: B1 on 2026-12-08 (closed): W1 phrase 1 (due today); W2 phrase 2 (due today)")
        sent = await self._record(learner, {"op": "send_sheet", "scope": "lesson"})
        assert not sent.failed and len(sent.delivery_items) == 1
        after = await self._record(learner, {"op": "topic_map"})
        assert after.text.splitlines()[-1] == (
            "latest lesson: B1 on 2026-12-08 (closed): W1 phrase 1 (due today); W2 phrase 2 (due today)")


class TestTheRoundsDirectionFollowsTheProjectsMode:
    """`due_today` lists each word with the way it is asked: a word to say is asked from its meaning to the word in
    every stage, the independent one included, and any other word from the word to its meaning in every stage."""

    async def _round(self, mode, use):
        from datetime import datetime, timezone

        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        from src.domain.project_mode import ProjectModeEntry
        world = World()
        world.service = WorkspaceService(world.store, registry_ledger=world.guard.ledger_for,
                                         registry_template=world.guard.catalogues, project_mode=world.guard.mode_of)
        since = datetime(2026, 12, 1, tzinfo=timezone.utc)
        modes = [ProjectModeEntry(mode=mode, since=since, generation=0)] if mode else []
        await world.sessions.create_project(USER, "vokabeln", "learning", SETTING, modes=modes)
        call = world.call(tools={LEARNER_RECORD_TOOL})
        await world.service.catalogue_record(call, "vokabeln", LEARNER_RECORD_TOOL,
                                             {"kind": "word", "op": "add", "word": "das Haus", "use": use}, TODAY)
        return await world.service.catalogue_record(call, "vokabeln", LEARNER_RECORD_TOOL, {"op": "due_today"}, TODAY)

    @pytest.mark.parametrize("mode", ["learning-independent", "learning-words", "learning-grammar", None])
    @pytest.mark.parametrize("use, direction", [("say", "meaning to word"), ("recognise", "word to meaning")])
    async def test_a_word_to_say_is_asked_meaning_to_word_in_every_stage(self, mode, use, direction):
        answer = await self._round(mode, use)
        assert not answer.failed and f"W1 · das Haus · {direction}" in answer.text


async def test_a_types_own_record_tool_finds_no_registry_here():
    # P8 (COACHING_PLATFORM_RFC §6.2 row 29): a type's tool writes through its own service; the host's record write
    # takes the general tools only, even on a project whose ledgers that tool writes.
    w = World()
    await w.sessions.create_project(USER, "vokabeln", "learning", SETTING)
    r = await w.service.catalogue_record(w.call(tools={"learner_record"}), "vokabeln", "learner_record",
                                         {"kind": "word", "op": "add", "word": "das Haus"}, TODAY)
    assert r.failed and "keeps no file this tool writes" in r.text
    assert w.store.live_text(USER, "projects/vokabeln/words.md") is None
