"""`learner_record`'s writes and reads (`WordsLedgerService.learner_record`, COACHING_PLATFORM_RFC §6.2 row 29): moved
here with the learner cases of `WorkspaceService.catalogue_record` in P8, unchanged. A word and its result written by
kind, the workspace refusing a text write to the words file; `due_today`, `topic_map` and `send_sheet` answer and write
nothing; the sheet only on a chat turn; the round's direction by the project's mode. Over the real
`ProjectRegistryGuard`, the shipped packages and an in-memory workspace store."""
from datetime import date

import pytest

from src.domain.run_project import run_project_scope
from src.services.coaching_types.learning.words_ledger_service import WordsLedgerService
from tests.unit.services.test_workspace_service_catalogue_record import SETTING, TODAY, USER
from tests.unit.services.test_workspace_service_catalogue_record import World as _HostWorld


# --- a Learning project's learner_record (its own tool, owner decision R7) --------------------------------------------

LEARNING_SLUG = "vokabeln"
WORDS_FILE = f"projects/{LEARNING_SLUG}/words.md"


class World(_HostWorld):
    """The host's world (the workspace service a text write goes through) with `learner_record`'s own service over
    the same store and guard, as composition builds it (`coaching_setup.build_words_ledger`, P8)."""

    def __init__(self) -> None:
        super().__init__()
        self.words = WordsLedgerService(self.store, self.guard.catalogues)


@pytest.fixture
async def learner():
    w = World()
    await w.sessions.create_project(USER, LEARNING_SLUG, "learning", SETTING)
    return w


class TestTheLearnerRecord:
    async def _record(self, world, args: dict, today: date = TODAY):
        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(tools={LEARNER_RECORD_TOOL})
        return await world.words.learner_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, today)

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
        return await world.words.learner_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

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
        assert not call.failed and call.text.endswith(" · B1 · call · - · -")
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
        return await world.words.learner_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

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
        return await world.words.learner_record(call, LEARNING_SLUG, LEARNER_RECORD_TOOL, args, TODAY)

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
        world.words = WordsLedgerService(world.store, world.guard.catalogues, project_mode=world.guard.mode_of)
        since = datetime(2026, 12, 1, tzinfo=timezone.utc)
        modes = [ProjectModeEntry(mode=mode, since=since, generation=0)] if mode else []
        await world.sessions.create_project(USER, "vokabeln", "learning", SETTING, modes=modes)
        call = world.call(tools={LEARNER_RECORD_TOOL})
        await world.words.learner_record(call, "vokabeln", LEARNER_RECORD_TOOL,
                                         {"kind": "word", "op": "add", "word": "das Haus", "use": use}, TODAY)
        return await world.words.learner_record(call, "vokabeln", LEARNER_RECORD_TOOL, {"op": "due_today"}, TODAY)

    @pytest.mark.parametrize("mode", ["learning-independent", "learning-words", "learning-grammar", None])
    @pytest.mark.parametrize("use, direction", [("say", "meaning to word"), ("recognise", "word to meaning")])
    async def test_a_word_to_say_is_asked_meaning_to_word_in_every_stage(self, mode, use, direction):
        answer = await self._round(mode, use)
        assert not answer.failed and f"W1 · das Haus · {direction}" in answer.text


class TestTheWritePath:
    """The registry write path `WordsLedgerService` keeps beside the workspace service's (REQ-ARCH-22): the same branches
    as `TestARecordWrite` of test_workspace_service_catalogue_record.py, on the words file (P8). Each failure is a result,
    never a raise, with nothing written, and one `[Workspace] op=learner_record` line."""

    ADD = {"kind": "word", "op": "add", "word": "das Haus", "meaning": "the house"}

    async def _record(self, world, args=None, slug=LEARNING_SLUG):
        from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
        call = world.call(tools={LEARNER_RECORD_TOOL})
        return await world.words.learner_record(call, slug, LEARNER_RECORD_TOOL, args or self.ADD, TODAY)

    @staticmethod
    def _line(caplog) -> str:
        (line,) = [r.getMessage() for r in caplog.records if "[Workspace] op=learner_record" in r.getMessage()]
        return line

    async def test_a_write_over_the_file_cap_is_refused_with_the_caps_reason(self, learner, monkeypatch, caplog):
        import src.domain.workspace as workspace
        monkeypatch.setattr(workspace, "MAX_TEXT_FILE_BYTES", 10)
        with caplog.at_level("INFO"):
            r = await self._record(learner)
        assert r.failed and r.text.startswith("Tool note: nothing was written: ") and "text file over" in r.text
        assert learner.store.live_text(USER, WORDS_FILE) is None and "result=refused:caps" in self._line(caplog)

    async def test_a_write_that_lost_the_race_is_rebuilt_on_the_new_text_and_written_once(self, learner):
        assert not (await self._record(learner)).failed
        before = learner.store.live_text(USER, WORDS_FILE)
        other = before + before.replace("W1 · das Haus · the house", "W2 · die Tür · the door")   # a concurrent add
        learner.store.before_put.append(lambda: learner.store.seed(USER, WORDS_FILE, other))
        r = await self._record(learner, {"kind": "word", "op": "add", "word": "der Tisch"})
        assert not r.failed, r.text
        text = learner.store.live_text(USER, WORDS_FILE)
        assert text.startswith(other) and "W3 · der Tisch" in text   # the other write kept, the next id taken
        assert len(learner.store.versions_of(USER, WORDS_FILE)) == 3     # the first add, the other, this one

    async def test_two_lost_races_answer_that_nothing_was_written(self, learner, caplog):
        learner.store.seed(USER, WORDS_FILE, "")
        learner.store.before_put.extend([lambda: learner.store.seed(USER, WORDS_FILE, "\n"),
                                         lambda: learner.store.seed(USER, WORDS_FILE, "\n\n")])
        with caplog.at_level("INFO"):
            r = await self._record(learner)
        assert r.failed and r.text.startswith("Tool note: nothing was written: the project's files could not be")
        assert learner.store.live_text(USER, WORDS_FILE) == "\n\n" and "result=conflict" in self._line(caplog)

    async def test_a_store_failure_is_a_result_never_a_raise_and_logged_as_an_error(self, learner, caplog):
        learner.store.fail_next["read"] = [RuntimeError("down")]
        with caplog.at_level("INFO"):
            r = await self._record(learner)
        assert r.failed and "could not be written right now" in r.text
        assert learner.store.live_text(USER, WORDS_FILE) is None
        assert "result=error" in self._line(caplog)
        assert any(rec.levelname == "ERROR" and "store failure op=learner_record" in rec.getMessage()
                   for rec in caplog.records)

    @pytest.mark.parametrize("slug", ["other-project", "garden-shed"])
    async def test_a_project_with_no_file_this_tool_writes_is_refused(self, learner, slug, caplog):
        # no project at all, and a project whose template has no Learning registry (a goal project)
        if slug == "garden-shed":
            await learner.sessions.create_project(USER, slug, "goal", SETTING)
        with caplog.at_level("INFO"):
            r = await self._record(learner, slug=slug)
        assert r.failed and "this project keeps no file this tool writes" in r.text
        assert "result=refused:no_registry" in self._line(caplog)
