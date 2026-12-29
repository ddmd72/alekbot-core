"""An assessment meeting gone over once more by a pass of the fold, end to end (COACHING_PLATFORM_RFC §5.7): the fold task's own
delivery over the project's stored turns, its runner of passes, the kernel's pass, writer and store, and Learning's half as composition
builds it. The fold's answer and the pass's are scripts; everything between them is what runs. Every value is a marker."""
import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import (ServicesDeps, TypeEntry, _shelf, coaching_fold_records, coaching_fold_writes, coaching_folds,
                                            learning_fold, learning_services)
from src.composition.project_fold_setup import archive_text
from src.domain.coaching.extension.services import ProgrammeRef
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.project import ProjectTurnDraft, TurnKind
from src.domain.project_fold import parse_fold_output
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.talk_pass import TalkPass
from src.services.coaching.unread_sittings import UnreadSittings
from src.services.project_fold_files import ProjectFoldFiles
from src.services.project_fold_passes import ProjectFoldPasses
from src.services.project_fold_task import FoldSideServices, ProjectFoldTask
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.learning_kit import PACKAGES
from tests.unit.coaching.write_world import ZONE
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_acquaintance import WEEK
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
from tests.unit.services.test_project_fold_task import _success

ONE, TWO = "Línea uno de prueba.", "Línea dos de prueba."
CORNER = {"value": "in_part", "check": "not seen yet: toy corner"}


def entry(id_, mark, covers, *quotes, missing=""):
    """One brick of the reader's answer; a quote: the learner's words, what they show, the message's number."""
    return {"id": id_, "mark": mark, "covers": covers, "missing": missing, "quotes": [
        {"m": m, "text": text, "shows": shows, "copied": False} for text, shows, m in quotes]}


class Reader:
    """The model a pass asks: each call answers the script's bricks that are on its list, as the model is told to."""

    def __init__(self) -> None:
        self.bricks, self.messages, self.dies = [], [], 0

    async def ask(self, user_id, account_id, slug, seqs, call):
        self.messages.append(call.text)
        if self.dies:
            self.dies -= 1
            raise asyncio.CancelledError()
        answer = {"bricks": [b for b in self.bricks if f"- {b['id']} · " in call.text]}
        call.read(answer)
        return answer


class Course(LessonWorld):
    """A course in its intake, whose talk is folded, with the pass of the fold."""

    def __init__(self, kit_db):
        super().__init__(kit_db)
        self.model = Reader()
        host = self.host

        def clock():
            return self.clock.now
        deps = ServicesDeps(host.projects, host.store, host.guard, records=self.store)
        reader = ProgrammeReader(self.store, REGISTRY, {"learning": learning_services(deps)})
        folds = coaching_folds(REGISTRY, deps, (TypeEntry("learning", descriptor, learning_services, fold=learning_fold),))
        writes = coaching_fold_writes(REGISTRY, self.store, reader, self.kernel.write, folds)
        users, files = SimpleNamespace(get_user=self._user), ProjectFoldFiles(host.service, host.store)
        talk_pass = TalkPass(self.store, REGISTRY, reader.read, folds, archive_text(files), writes)
        self.unread = UnreadSittings(self.store, folds).unread
        side = dict(records=coaching_fold_records(REGISTRY, self.store, reader, folds), writes=writes, writes_at_fold=frozenset(folds))
        self.fold_task = ProjectFoldTask(
            store=host.projects, files=files, packages=PACKAGES, run_fold=self._run_fold, user_repo=users,
            notifications=SimpleNamespace(notify_ui_notice=self._told), agent_budget_s=1320, clock=clock, monotonic=lambda: 0.0,
            side=FoldSideServices(**side, passes=ProjectFoldPasses(
                host.projects, (talk_pass,), lambda *args: self.model.ask(*args), 600.0, PACKAGES.policy)))

    async def _user(self, user_id):
        return SimpleNamespace(is_active=True, account_id="a1", config=SimpleNamespace(timezone=ZONE))

    async def _told(self, *args, **kwargs):
        return True

    async def _run_fold(self, user_id, account_id, slug, seqs, blocks, live_state, check=None):
        output = {"sections": {"Focus": "Toy focus.", "Next step": "Toy step.", "Handoff": "Toy status."}, "items": [],
                  "records": [], "log": [], "keep": [], "off_topic": [], "type_writes": []}
        assert not check(parse_fold_output(json.dumps(output)))
        return _success(output)

    async def intake(self):
        await self.begin((), bound_for="intake")
        await self.wrote((await self.turn()).coaching("start", *WEEK))
        return self

    async def says(self, words, answer="Vale.", spoken=False, **lesson):
        """A message, what the tutor does with the lesson in its run, and the turn as the project keeps it; its number."""
        self.clock.now += timedelta(minutes=1)
        turn, now = await self.turn(words), self.clock.now
        if lesson:
            await self.wrote(turn.lesson(**lesson))
        return (await self.host.projects.append_turn(USER, SLUG, ProjectTurnDraft(
            kind=TurnKind.OWNER, created_at=now, started_at=now, message_at=now, text=words, answer=answer, prompt_text=answer,
            spoken=spoken), f"t-{self.turns}")).seq

    async def meeting(self, *messages):
        """A meeting of `messages`, between a word before it and one after; the numbers of the messages in it."""
        await self.says("Toy hello.")
        await self.says("Toy start.", action="open", line="trial")
        numbers = [await self.says(words) for words in messages]
        await self.says("Toy goodbye.", action="close", ran="yes")
        await self.says("Toy chat.")
        return numbers

    async def fold(self):
        self.clock.now += timedelta(hours=1.75)
        state = (await self.host.projects.get_project(USER, SLUG)).session
        answer = await self.fold_task({"user_id": USER, "slug": SLUG, "trigger": "idle", "generation": state.generation,
                                       "seq": state.last_owner_seq}, {})
        assert answer[0]["status"] == "folded"

    async def turns_kept(self):
        state = (await self.host.projects.get_project(USER, SLUG)).session
        return [t.seq for t in await self.host.projects.load_turns(USER, SLUG, range(1, state.next_seq))]

    async def labels(self):
        shelf = await _shelf(self.store)(ProgrammeRef(USER, SLUG))
        return {str(v.key): {k: held for k, held in v.fields.items() if held is not None} for v in shelf.labels}

    def quotes(self):
        return [(e["fields"]["item"], e["fields"]["verdict"], e["answer_text"]) for e in self.evidence()
                if e["evidence_kind"] == "learning:verdict"]


@pytest.fixture
async def course(kit_db):
    return await Course(kit_db).intake()


async def _first(course):
    one, two = await course.meeting(f"{ONE} {TWO}", "Caja roja. Línea tres mala.")
    course.model.bricks = [
        entry("G01", "right", "whole", (ONE, "right", one), (TWO, "right", one)),
        entry("G02", "right", "part", ("Caja roja.", "right", two), missing="toy corner"),
        entry("G03", "wrong", "part", ("Línea tres mala.", "wrong", two), missing="toy")]


async def _marked(course):
    assert course.quotes() == [("G01", "right", ONE), ("G01", "right", TWO), ("G02", "right", "Caja roja."),
                               ("G03", "wrong", "Línea tres mala.")]
    assert await course.labels() == {"G01:writing": {"value": "known_paper"}, "G02:writing": CORNER, "G03:writing": {"value": "unknown"}}
    assert await course.turns_kept() == []


async def test_a_meeting_is_folded_read_and_marked_and_its_turns_are_gone(course):
    await _first(course)
    await course.fold()
    await _marked(course)


async def test_a_request_holds_the_language_the_messages_of_the_meeting_by_number_and_the_bricks_and_not_the_talk(course):
    await course.says("Toy voice.", spoken=True)
    await _first(course)
    await course.fold()
    text = course.model.messages[0]
    assert "you were the tutor of a learner of Spanish." in text and "- G01 · " in text.partition("# The bricks\n")[2]
    index = text.partition("# The messages\n")[2].partition("\n\n")[0].split("\n")[1:]
    assert index == ['3 · "Toy start."', f'4 · "{ONE} {TWO}"', '5 · "Caja roja. Línea tres mala."', '6 · "Toy goodbye."']
    assert "Toy voice." not in text and "Toy chat." not in text and "Vale." not in text


async def test_a_meeting_all_of_it_spoken_aloud_asks_nothing(course):
    await course.says("Toy start.", spoken=True, action="open", line="trial")
    await course.says(ONE, spoken=True)
    await course.says("Toy goodbye.", spoken=True, action="close", ran="yes")
    await course.fold()
    assert course.model.messages == [] and await course.turns_kept() == []


async def test_the_next_meetings_list_shows_the_earlier_words_and_the_corner_and_two_meetings_make_it_whole(course):
    await _first(course)
    await course.fold()
    course.night(2)
    course.model.messages.clear()
    [three] = await course.meeting("Caja verde.")
    course.model.bricks = [entry("G02", "right", "whole", ("Caja verde.", "right", three))]
    await course.fold()
    asked = "\n".join(course.model.messages)
    assert 'earlier: in_part · "Caja roja." (right) · not seen yet: toy corner' in asked and "- G01 · " not in asked
    assert (await course.labels())["G02:writing"] == {"value": "known_paper"} and await course.turns_kept() == []


async def test_a_meeting_after_another_fold_of_that_day_is_marked_by_what_the_noon_did_not_show(course):
    """The noon's talk is gone from the session: what the learner read there is not theirs in the evening, the rest is."""
    await course.says("Toy noon.", answer="Di: Caja roja.")
    await course.fold()
    assert await course.turns_kept() == []
    await _first(course)
    await course.fold()
    assert course.quotes() == [("G01", "right", ONE), ("G01", "right", TWO), ("G03", "wrong", "Línea tres mala.")]
    assert set(await course.labels()) == {"G01:writing", "G03:writing"} and await course.turns_kept() == []
    assert course.model.messages and all("Toy noon" not in text for text in course.model.messages)


async def test_a_deploy_in_the_middle_of_the_reading_loses_nothing(course):
    await _first(course)
    course.model.dies = 1
    with pytest.raises(asyncio.CancelledError):
        await course.fold()
    assert course.quotes() == [] and len(await course.turns_kept()) == 6
    await course.fold()
    await _marked(course)


async def test_a_quote_the_store_did_not_take_leaves_its_label_to_what_is_on_record_and_the_fold_is_cut(course, monkeypatch):
    await _first(course)
    commit, seen = course.store.commit, []

    async def falls(*args, **kwargs):
        seen.append(1)
        if len(seen) == 2:                          # the second of the two quotes that make G01 whole
            raise RuntimeError("toy store down")
        return await commit(*args, **kwargs)
    monkeypatch.setattr(course.store, "commit", falls)
    await course.fold()
    assert course.quotes() == [("G01", "right", ONE), ("G02", "right", "Caja roja."), ("G03", "wrong", "Línea tres mala.")]
    assert await course.labels() == {"G01:writing": {"value": "in_part"}, "G02:writing": CORNER, "G03:writing": {"value": "unknown"}}
    assert await course.turns_kept() == []


async def test_a_delivery_that_died_between_the_writing_and_the_cut_asks_and_writes_nothing_twice(course, monkeypatch):
    await _first(course)
    cut, asked = course.host.projects.commit_cut, []

    async def dies(*args):
        asked.append(len(course.model.messages))
        raise asyncio.CancelledError()
    monkeypatch.setattr(course.host.projects, "commit_cut", dies)
    with pytest.raises(asyncio.CancelledError):
        await course.fold()
    monkeypatch.setattr(course.host.projects, "commit_cut", cut)
    course.model.bricks = []
    await course.fold()
    assert [len(course.model.messages)] == asked
    await _marked(course)
