"""The record tools' writes (decision project_catalogue_tool.md): `WorkspaceService.catalogue_record` builds a record's
line in code and writes the registry under the generation it read, re-reading once on a conflict; a run that declares a
record tool has its workspace writes to that registry refused; a delete of a project file takes the file's catalogue
records with it. Over the real `ProjectRegistryGuard`, the shipped packages and an in-memory workspace store."""
from datetime import date, datetime, timezone

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.project import AttachedModule, ProjectExecutionSetting
from src.domain.project_catalogue_texts import CATALOGUE_TOOL, LEARNING_TOOL
from src.domain.run_project import run_project_scope
from src.domain.user import PerformanceTier
from src.domain.workspace import WorkspaceCall
from src.services.learning_journal_writer import LearningJournalWriter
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
                                        registry_template=self.guard.catalogues, learning_sessions=self.projects,
                                        journal_writer=LearningJournalWriter(self.store))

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
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(tools={LEARNER_RECORD_TOOL})
        return await world.service.catalogue_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, today)

    async def test_a_word_and_its_result_are_written_by_kind_and_the_workspace_may_not_write_the_file(self, learner):
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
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

    async def test_an_unknown_kind_names_the_four(self, learner):
        r = await self._record(learner, {"kind": "words", "op": "add", "word": "das Haus"})
        assert r.failed and "its kinds are word, block, journal, profile" in r.text



class TestTheTopicMap:
    """A word that names a block is checked against the project's topics.md, read from the store; the lesson cap counts
    the words written there; a call review run's word is a call's; `topic_map` answers from both files and writes
    nothing."""

    async def _record(self, world, args: dict, origin: str = "chat"):
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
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
        from src.domain.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
        call = await self._record(learner, {"kind": "word", "op": "add", "word": "phrase 6", "block": "B1"},
                                  origin=TUTOR_CALL_RUN_ORIGIN)
        assert not call.failed and call.text.endswith(" · B1 · call")
        versions = len(learner.store.versions_of(USER, WORDS_FILE))
        answer = await self._record(learner, {"op": "topic_map"})
        assert not answer.failed and answer.text.splitlines() == [
            "Tool note: 1 topics.", "Topic one:", "B1 Block one · in progress · 0/4 hold · plan open",
            "latest lesson: B1 on 2026-12-08: W1 phrase 1 (due today); W2 phrase 2 (due today); W3 phrase 3 (due today)"]
        assert len(learner.store.versions_of(USER, WORDS_FILE)) == versions


class TestThePhraseSheet:
    """`send_sheet` renders the sheet from words.md as stored and returns it as the reply's file item; a lesson's sheet
    writes the lesson's journal row first (code's, about lesson), and the same sheet sent again writes no second row;
    nothing to send is a failed note with no item and nothing written."""

    JOURNAL_FILE = f"projects/{LEARNING_SLUG}/journal.md"

    async def _record(self, world, args: dict):
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(tools={LEARNER_RECORD_TOOL})
        return await world.service.catalogue_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

    async def _lesson(self, world) -> None:
        assert not (await self._record(world, {"kind": "block", "op": "add", "topic": "Topic one",
                                               "name": "Block one"})).failed
        for n in (1, 2, 3):
            added = await self._record(world, {"kind": "word", "op": "add", "word": f"phrase {n}",
                                               "meaning": f"meaning {n}", "block": "B1"})
            assert not added.failed, added.text

    async def test_a_lesson_sheet_is_the_reply_file_and_code_writes_the_lessons_journal_row_once(self, learner):
        await self._lesson(learner)
        sent = await self._record(learner, {"op": "send_sheet", "scope": "lesson"})
        assert not sent.failed and "The lesson of B1 on 2026-12-08 is closed" in sent.text
        [item] = sent.delivery_items
        assert item.type == "rich_content" and item.data["content_type"] == "file"
        assert item.data["data"]["content"] == "\n".join([
            "# Topic one · Block one · 2026-12-08", "", "phrase 1", "meaning 1", "", "phrase 2", "meaning 2", "",
            "phrase 3", "meaning 3", ""])
        journal = learner.store.live_text(USER, self.JOURNAL_FILE)
        assert journal.count(" · lesson · ") == 1 and (
            "J1 · 2026-12-08 · lesson · lesson of B1 Block one on 2026-12-08 closed, its sheet sent: W1 phrase 1; "
            "W2 phrase 2; W3 phrase 3") in journal
        assert sent.generations == {self.JOURNAL_FILE: learner.store.versions_of(USER, self.JOURNAL_FILE)[-1].generation}
        again = await self._record(learner, {"op": "send_sheet", "scope": "lesson"})
        assert not again.failed and len(again.delivery_items) == 1 and again.generations == {}
        assert learner.store.live_text(USER, self.JOURNAL_FILE) == journal

    async def test_a_block_sheet_writes_no_journal_row_and_an_empty_one_attaches_nothing(self, learner):
        await self._lesson(learner)
        block = await self._record(learner, {"op": "send_sheet", "scope": "block", "block": "B1"})
        assert not block.failed and len(block.delivery_items) == 1 and block.generations == {}
        assert not learner.store.versions_of(USER, self.JOURNAL_FILE)
        assert not (await self._record(learner, {"kind": "block", "op": "add", "topic": "Topic one",
                                                 "name": "Block two"})).failed
        empty = await self._record(learner, {"op": "send_sheet", "scope": "block", "block": "B2"})
        from src.domain.learner_record_texts import SHEET_EMPTY
        assert not empty.failed and empty.text == SHEET_EMPTY
        assert empty.delivery_items == ()


class TestTheSheetOnlyOnAChatTurn:
    """`send_sheet` goes out only on the owner's chat turn (run origin `chat`), the one run whose reply items the chat
    handler delivers; on any other run it is a `Tool error:` with no file and no lesson row. Once a lesson's sheet is
    sent, topic_map shows that lesson closed, read from code's journal row."""

    JOURNAL_FILE = f"projects/{LEARNING_SLUG}/journal.md"

    async def _record(self, world, args: dict, origin: str = "chat"):
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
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
        from src.domain.learner_record_texts import SHEET_NOT_IN_CHAT
        await self._lesson(learner)
        refused = await self._record(learner, {"op": "send_sheet", "scope": "lesson"}, origin=origin)
        assert refused.failed and refused.text == SHEET_NOT_IN_CHAT and refused.text.startswith("Tool error:")
        assert refused.delivery_items == () and not learner.store.versions_of(USER, self.JOURNAL_FILE)

    async def test_on_a_chat_turn_the_sheet_goes_out_and_topic_map_shows_the_lesson_closed(self, learner):
        await self._lesson(learner)
        before = await self._record(learner, {"op": "topic_map"})
        assert before.text.splitlines()[-1] == (
            "latest lesson: B1 on 2026-12-08: W1 phrase 1 (due today); W2 phrase 2 (due today)")
        sent = await self._record(learner, {"op": "send_sheet", "scope": "lesson"})
        assert not sent.failed and len(sent.delivery_items) == 1
        after = await self._record(learner, {"op": "topic_map"})
        # topic_map reads only the session record, which cannot tell a sheet's close from code's 7-day close (D13)
        assert after.text.splitlines()[-1] == (
            "latest lesson: B1 on 2026-12-08 (closed): W1 phrase 1 (due today); W2 phrase 2 (due today)")

    async def test_a_block_sheet_does_not_close_the_lesson(self, learner):
        await self._lesson(learner)
        assert not (await self._record(learner, {"op": "send_sheet", "scope": "block", "block": "B1"})).failed
        shown = await self._record(learner, {"op": "topic_map"})
        assert "(closed" not in shown.text


class TestTheRoundsDirectionFollowsTheProjectsMode:
    """`due_today` lists each word with the way it is asked: a word to say is asked from its meaning to the word in
    every stage, the independent one included, and any other word from the word to its meaning in every stage."""

    async def _round(self, mode, use):
        from datetime import datetime, timezone

        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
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


class TestTheSession:
    """`learner_record`'s session (`learning_session`): the tutor's `open` and `close` on a reply to the learner's own
    message and a run holding the run-start read, a lesson that opens with its first phrase and closes with its sheet.
    Over the real project store on the fake database, so the conditional writes are the store's own."""

    JOURNAL_FILE = f"projects/{LEARNING_SLUG}/journal.md"
    STARTED = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)
    GROUP = {"op": "open", "kind": "session", "session_kind": "first meeting with a grammar form",
             "why": "the garden group meeting needs questions", "item": "G09c",
             "session_plan": ["task with four question places", "explain", "noticing", "practice", "free task"]}

    def _run(self, world, origin="chat", *, read=True, session=None):
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
        from src.domain.learning_run_start import RunSession
        run = RunSession(read=read, session=session, started_at=self.STARTED)
        return world.call(origin=origin, tools={LEARNER_RECORD_TOOL}).__class__(
            user_id=USER, origin=origin, record_tools=frozenset({LEARNER_RECORD_TOOL}), run_session=run), run

    async def _record(self, world, call, args: dict):
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
        return await world.service.catalogue_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

    async def _stored(self, world):
        return (await world.projects.get_project(USER, LEARNING_SLUG)).learning_session

    async def _journal(self, world) -> str:
        return world.store.live_text(USER, self.JOURNAL_FILE) if world.store.versions_of(USER, self.JOURNAL_FILE) else ""

    async def _lesson_phrase(self, world, call, n: int = 1):
        return await self._record(world, call, {"kind": "word", "op": "add", "word": f"phrase {n}",
                                                "meaning": f"meaning {n}", "block": "B1"})

    @pytest.fixture
    async def course(self, learner):
        call, _ = self._run(learner)
        assert not (await self._record(learner, call, {"kind": "block", "op": "add", "topic": "Topic one",
                                                       "name": "Block one"})).failed
        return learner

    async def test_the_tutor_opens_a_session_that_starts_counting_from_the_runs_start(self, learner):
        call, run = self._run(learner)
        opened = await self._record(learner, call, self.GROUP)
        assert not opened.failed and "is open" in opened.text, opened.text
        stored = await self._stored(learner)
        assert (stored.kind, stored.item, stored.last_learner_turn_at) == (
            "first meeting with a grammar form", "G09c", self.STARTED)
        assert stored.plan[:2] == ["task with four question places", "explain"] and run.session == stored

    async def test_a_second_session_is_refused_until_the_first_closes(self, learner):
        call, _ = self._run(learner)
        await self._record(learner, call, self.GROUP)
        refused = await self._record(learner, call, {**self.GROUP, "item": "G01", "session_kind": "a check"})
        assert refused.failed and "close it first" in refused.text
        assert (await self._stored(learner)).item == "G09c"

    async def test_kind_lesson_is_refused_on_an_item_the_open_session_is_not_on(self, learner):
        call, _ = self._run(learner)
        refused = await self._record(learner, call, {**self.GROUP, "session_kind": "lesson", "item": "B1"})
        assert refused.failed and "opens itself" in refused.text and await self._stored(learner) is None

    @pytest.mark.parametrize("kind", [None, "lesson", "a check"], ids=["no-kind", "kind-lesson", "another-kind"])
    async def test_an_open_on_the_open_sessions_item_replaces_its_why_and_plan_and_keeps_the_stored_kind(
            self, course, kind):
        call, run = self._run(course)
        assert "is now open" in (await self._lesson_phrase(course, call)).text
        args = {"op": "open", "kind": "session", "item": "B1", "why": "the garden shed plan needs numbers",
                "session_plan": ["recall", "three phrases", "scene"]}
        if kind:
            args["session_kind"] = kind
        replaced = await self._record(course, call, args)
        assert not replaced.failed and "its kind stays" in replaced.text, replaced.text
        stored = await self._stored(course)
        assert (stored.kind, stored.why, stored.plan) == ("lesson", "the garden shed plan needs numbers",
                                                          ["recall", "three phrases", "scene"])
        assert stored.last_learner_turn_at == self.STARTED and run.session == stored

    @pytest.mark.parametrize("origin", ["background:learning_clock", "background:tutor_call", "voice:send_to_chat"])
    async def test_a_run_the_learner_did_not_start_opens_and_closes_nothing(self, learner, origin):
        call, _ = self._run(learner, origin)
        refused = await self._record(learner, call, self.GROUP)
        assert refused.failed and "not on a run the learner started" in refused.text
        assert await self._stored(learner) is None

    @pytest.mark.parametrize("holder", [False, None], ids=["holder-not-read", "no-holder"])
    async def test_a_run_with_no_run_start_read_reads_the_record_once_and_its_ops_work(self, learner, holder):
        from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
        call, run = self._run(learner, read=False)
        if holder is None:
            call = WorkspaceCall(user_id=USER, origin="chat", record_tools=frozenset({LEARNER_RECORD_TOOL}))
        opened = await self._record(learner, call, self.GROUP)
        assert not opened.failed, opened.text
        if holder is not None:
            assert run.read and run.session == await self._stored(learner)      # the first read filled the run's copy
        closed = await self._record(learner, call, {"op": "close", "kind": "session", "outcome": "done"})
        assert not closed.failed and await self._stored(learner) is None

    async def test_a_record_that_cannot_be_read_says_so_and_is_never_none_open(self, learner):
        call, _ = self._run(learner, read=False)

        class Down:
            async def get_project(self, user_id, slug):
                raise OSError("the record is down")

        learner.service._learning_sessions = Down()
        for args in (self.GROUP, {"op": "close", "kind": "session", "outcome": "done"}):
            refused = await self._record(learner, call, args)
            assert refused.failed and "could not be read" in refused.text and "no session is open" not in refused.text

    async def test_a_close_writes_its_row_and_clears_the_field(self, learner):
        call, run = self._run(learner)
        await self._record(learner, call, self.GROUP)
        closed = await self._record(learner, call, {"op": "close", "kind": "session",
                                                    "outcome": "four question places answered"})
        assert not closed.failed and "journal row written" in closed.text, closed.text
        assert await self._stored(learner) is None and run.session is None
        assert ('session "first meeting with a grammar form" on G09c closed: four question places answered'
                in await self._journal(learner))
        again = await self._record(learner, call, {"op": "close", "kind": "session", "outcome": "x"})
        assert again.failed and "nothing to close" in again.text

    async def test_a_close_needs_an_outcome_of_a_line(self, learner):
        call, _ = self._run(learner)
        await self._record(learner, call, self.GROUP)
        for outcome in ("", "x" * 201):
            refused = await self._record(learner, call, {"op": "close", "kind": "session", "outcome": outcome})
            assert refused.failed and "outcome" in refused.text
        assert await self._stored(learner) is not None

    async def test_a_session_that_changed_since_the_run_began_is_refused_and_nothing_is_written(self, learner):
        other_call, _ = self._run(learner)
        await self._record(learner, other_call, self.GROUP)          # another write landed after this run's read
        call, _ = self._run(learner)                                  # the run read "none open"
        opened = await self._record(learner, call, {**self.GROUP, "item": "G01"})
        assert opened.failed and "changed since this run began" in opened.text
        stale_call, _ = self._run(learner, session=(await self._stored(learner)).model_copy(update={"why": "old"}))
        closed = await self._record(learner, stale_call, {"op": "close", "kind": "session", "outcome": "done"})
        assert closed.failed and "changed since this run began" in closed.text
        assert (await self._stored(learner)).item == "G09c" and await self._journal(learner) == ""

    async def test_one_run_may_open_and_then_close(self, learner):
        call, _ = self._run(learner)
        assert not (await self._record(learner, call, self.GROUP)).failed
        assert not (await self._record(learner, call, {"op": "close", "kind": "session", "outcome": "done"})).failed
        assert not (await self._record(learner, call, {**self.GROUP, "item": "G01"})).failed
        assert (await self._stored(learner)).item == "G01"

    @pytest.mark.parametrize("origin", ["chat", "background:learning_clock"])
    async def test_the_first_lesson_phrase_opens_the_lesson_on_any_run_and_the_next_changes_nothing(
            self, course, origin):
        call, run = self._run(course, origin)
        first = await self._lesson_phrase(course, call, 1)
        assert not first.failed and "The lesson of B1 is now open" in first.text and "\n" not in first.text
        stored = await self._stored(course)
        assert (stored.kind, stored.item, stored.why, stored.plan) == ("lesson", "B1", "", [])
        assert stored.last_learner_turn_at == self.STARTED and run.session == stored
        second = await self._lesson_phrase(course, call, 2)
        assert not second.failed and "is now open" not in second.text and await self._stored(course) == stored

    async def test_a_call_reviews_phrase_opens_no_lesson(self, course):
        call, _ = self._run(course, "background:tutor_call")
        assert not (await self._lesson_phrase(course, call)).failed
        assert await self._stored(course) is None

    async def test_with_another_session_open_the_phrase_is_stored_and_the_note_says_no_lesson_opened(self, course):
        call, _ = self._run(course)
        await self._record(course, call, self.GROUP)
        phrase = await self._lesson_phrase(course, call)
        assert not phrase.failed and "no lesson of B1 was opened because another session is open" in phrase.text
        assert "phrase 1" in course.store.live_text(USER, f"projects/{LEARNING_SLUG}/words.md")
        assert (await self._stored(course)).item == "G09c"

    async def test_the_lessons_sheet_closes_the_lesson_session_and_a_block_sheet_does_not(self, course):
        call, run = self._run(course)
        await self._lesson_phrase(course, call)
        assert not (await self._record(course, call, {"op": "send_sheet", "scope": "block", "block": "B1"})).failed
        assert (await self._stored(course)).kind == "lesson"
        assert "(closed" not in (await self._record(course, call, {"op": "topic_map"})).text
        sent = await self._record(course, call, {"op": "send_sheet", "scope": "lesson"})
        assert not sent.failed and await self._stored(course) is None and run.session is None
        assert "(closed)" in (await self._record(course, call, {"op": "topic_map"})).text

    async def test_a_sheet_does_not_close_another_kind_of_session(self, course):
        call, _ = self._run(course)
        await self._lesson_phrase(course, call)
        await self._record(course, call, {"op": "close", "kind": "session", "outcome": "not needed"})
        await self._record(course, call, {**self.GROUP, "item": "B1"})
        assert not (await self._record(course, call, {"op": "send_sheet", "scope": "lesson"})).failed
        assert (await self._stored(course)).item == "B1"

    async def test_a_session_write_after_the_runs_read_refreshes_the_copy_and_the_sheet_still_closes(self, course):
        call, run = self._run(course)
        await self._lesson_phrase(course, call)
        moved = (await self._stored(course)).model_copy(update={"why": "a write landed after this run's read"})
        await course.projects.update_learning_session(USER, LEARNING_SLUG, moved, expected=await self._stored(course))
        sent = await self._record(course, call, {"op": "send_sheet", "scope": "lesson"})
        assert not sent.failed and "is closed, and code wrote its journal row" in sent.text, sent.text
        assert await self._stored(course) is None and run.session is None

    async def test_a_tutors_refusal_after_a_moved_record_names_what_is_open_now(self, course):
        call, run = self._run(course)
        await self._lesson_phrase(course, call)
        moved = (await self._stored(course)).model_copy(update={"why": "changed by another write"})
        await course.projects.update_learning_session(USER, LEARNING_SLUG, moved, expected=await self._stored(course))
        refused = await self._record(course, call, {"op": "close", "kind": "session", "outcome": "done"})
        assert refused.failed and "changed since this run began" in refused.text and '"lesson" on B1' in refused.text
        assert run.session == await self._stored(course)                   # the copy is fresh: a retry can work
        retried = await self._record(course, call, {"op": "close", "kind": "session", "outcome": "done"})
        assert not retried.failed and await self._stored(course) is None

    async def test_a_lesson_sheet_leaves_another_open_session_open_and_says_how_to_close_it(self, course):
        call, _ = self._run(course)
        await self._lesson_phrase(course, call)
        await self._record(course, call, {"op": "close", "kind": "session", "outcome": "paused"})
        await self._record(course, call, {**self.GROUP, "item": "G01", "session_kind": "a check"})
        sent = await self._record(course, call, {"op": "send_sheet", "scope": "lesson"})
        assert not sent.failed and '"a check" on G01' in sent.text and "stays open" in sent.text
        assert "op close" in sent.text and (await self._stored(course)).item == "G01"

    async def test_a_lessons_topic_map_line_says_closed_open_or_not_known(self, course):
        call, _ = self._run(course)
        await self._lesson_phrase(course, call)
        assert "(closed" not in (await self._record(course, call, {"op": "topic_map"})).text
        course.service._learning_sessions = type("Down", (), {"get_project": _raise_os_error})()
        unknown_call, _ = self._run(course, read=False)
        assert "not known" in (await self._record(course, unknown_call, {"op": "topic_map"})).text

    async def test_kind_lesson_with_any_capitals_is_refused_and_the_refusal_names_the_open_lesson(self, course):
        call, _ = self._run(course)
        await self._lesson_phrase(course, call)
        refused = await self._record(course, call, {**self.GROUP, "session_kind": " Lesson ", "item": "B2"})
        assert refused.failed and "a lesson is open on B1" in refused.text
        await self._record(course, call, {"op": "close", "kind": "session", "outcome": "done"})
        refused = await self._record(course, call, {**self.GROUP, "session_kind": "LESSON", "item": "B2"})
        assert refused.failed and "opens itself with its first phrase" in refused.text and "is open on" not in refused.text


async def _raise_os_error(self, user_id, slug):
    raise OSError("the record is down")
