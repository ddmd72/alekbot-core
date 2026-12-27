"""An assessment meeting read once more, end to end (COACHING_PLATFORM_RFC §5.7, hook 10): the fold task's own delivery over the
project's stored turns, the hook, the task of the reading, the kernel's writer and store, and Learning's half as composition
builds it. The fold's answer and the reader's are scripts; everything between them is what runs. Every value is a marker."""
import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_checker_setup import build_talk_reader
from src.composition.coaching_setup import (ServicesDeps, TypeEntry, _shelf, coaching_fold_records, coaching_fold_writes, coaching_folds,
                                            learning_fold, learning_services)
from src.composition.project_fold_setup import archive_text
from src.domain.agent import AgentResponse
from src.domain.coaching.extension.services import ProgrammeRef
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.project import ProjectTurnDraft, TurnKind
from src.domain.project_fold import parse_fold_output
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.talk_keeper import TalkKeeper
from src.services.coaching.talk_read_queue import TalkReadQueue
from src.services.coaching.talk_read_task import TalkCalls, TalkReadTask
from src.services.project_fold_files import ProjectFoldFiles
from src.services.project_fold_task import FoldSideServices, ProjectFoldTask
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.learning_kit import PACKAGES
from tests.unit.coaching.talk_world import Queue
from tests.unit.coaching.write_world import ZONE
from tests.unit.coaching_types.learning.lesson_world import LINES, LessonWorld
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
    """The graph's agent factory: each call answers the script's bricks that are on its list, as the model is told to."""

    def __init__(self) -> None:
        self.bricks, self.messages, self.dies = [], [], 0

    async def build_coaching_talk_reader_agent(self, user_id):
        return SimpleNamespace(process=self.process)

    async def process(self, message):
        text = message.payload["text"]
        self.messages.append(text)
        if self.dies:
            self.dies -= 1
            raise asyncio.CancelledError()
        return AgentResponse.success(task_id="toy", agent_id="toy", result={
            "bricks": [b for b in self.bricks if f"- {b['id']} · " in text]})


class Course(LessonWorld):
    """A course in its intake, whose talk is folded; `on`: the switch; `hook`: whether the fold has hook 10 at all."""

    def __init__(self, kit_db, hook=True):
        super().__init__(kit_db)
        self.on, self.queue, self.model = True, Queue(), Reader()
        host = self.host

        def clock():
            return self.clock.now
        deps = ServicesDeps(host.projects, host.store, host.guard, records=self.store)
        reader = ProgrammeReader(self.store, REGISTRY, {"learning": learning_services(deps)})
        folds = coaching_folds(REGISTRY, deps, (TypeEntry("learning", descriptor, learning_services, fold=learning_fold),))
        writes = coaching_fold_writes(REGISTRY, self.store, reader, self.kernel.write, folds)
        users, files = SimpleNamespace(get_user=self._user), ProjectFoldFiles(host.service, host.store)
        talks = TalkReadQueue(self.queue, self.store, REGISTRY, folds, lambda: self.on, clock)
        side = dict(records=coaching_fold_records(REGISTRY, self.store, reader, folds), writes=writes, writes_at_fold=frozenset(folds))
        self.fold_task = ProjectFoldTask(
            store=host.projects, files=files, packages=PACKAGES, run_fold=self._run_fold, user_repo=users,
            notifications=SimpleNamespace(notify_ui_notice=self._told), agent_budget_s=1320, clock=clock, monotonic=lambda: 0.0,
            side=FoldSideServices(**side, **({"talk_leaves": talks.talk_leaves} if hook else {})))
        self.read_task = TalkReadTask(users, host.projects, self.store, REGISTRY, reader.read, folds,
                                      TalkCalls(build_talk_reader(self.model), archive_text(files), writes), talks, TalkKeeper(self.store, host.projects, REGISTRY, clock),
                                      lambda: self.on, clock)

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

    async def deliver(self):
        """Every task that waits, the clock moving on by its delay."""
        while self.queue.waiting:
            task = self.queue.waiting.pop(0)
            self.clock.now += timedelta(seconds=task["delay"])
            assert (await self.read_task(task["payload"], {}))[1] == 200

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
    assert await course.turns_kept() == [] and (await course.store.talk_read(USER, SLUG)).waiting == ()


async def test_a_meeting_is_folded_read_and_marked_and_its_turns_are_gone(course):
    await _first(course)
    await course.fold()
    assert len(await course.turns_kept()) == 6 and course.quotes() == [] and course.model.messages == []
    await course.deliver()
    await _marked(course)


async def test_the_reader_is_shown_the_language_the_bricks_and_the_talk_by_numbers(course):
    await course.says("Toy voice.", spoken=True)
    await _first(course)
    await course.fold()
    await course.deliver()
    text = course.model.messages[0]
    assert text.startswith("The language: Spanish\n\n# The bricks\n") and "- G01 · " in text
    talk = text.partition("# The talk\n")[2]
    assert talk.startswith("[1] learner (not typed, not of this sitting):\nToy voice.\n\n[1] tutor (not of this sitting):\nVale.")
    assert f"[4] learner:\n{ONE} {TWO}\n\n[4] tutor:\nVale.\n\n[5] learner:" in talk
    assert talk.endswith("[7] learner (not of this sitting):\nToy chat.\n\n[7] tutor (not of this sitting):\nVale.")


async def test_the_next_meetings_list_shows_the_earlier_words_and_the_corner_and_two_meetings_make_it_whole(course):
    await _first(course)
    await course.fold()
    await course.deliver()
    course.night(2)
    course.model.messages.clear()
    [three] = await course.meeting("Caja verde.")
    course.model.bricks = [entry("G02", "right", "whole", ("Caja verde.", "right", three))]
    await course.fold()
    await course.deliver()
    asked = "\n".join(course.model.messages)
    assert 'earlier: in_part · "Caja roja." (right) · not seen yet: toy corner' in asked and "- G01 · " not in asked
    assert (await course.labels())["G02:writing"] == {"value": "known_paper"} and await course.turns_kept() == []


async def test_a_meeting_after_another_fold_of_that_day_is_marked_by_what_the_noon_did_not_show(course):
    """The noon's talk is gone from the session: what the learner read there is not theirs in the evening, the rest is."""
    await course.says("Toy noon.", answer="Di: Caja roja.")
    await course.fold()
    assert await course.turns_kept() == [] and course.queue.waiting == []
    await _first(course)
    await course.fold()
    await course.deliver()
    assert course.quotes() == [("G01", "right", ONE), ("G01", "right", TWO), ("G03", "wrong", "Línea tres mala.")]
    assert set(await course.labels()) == {"G01:writing", "G03:writing"} and await course.turns_kept() == []
    assert course.model.messages and all("Toy noon" not in text for text in course.model.messages)


async def test_a_deploy_in_the_middle_of_the_reading_loses_nothing(course):
    await _first(course)
    await course.fold()
    course.model.dies = 1
    payload = course.queue.waiting.pop(0)["payload"]
    with pytest.raises(asyncio.CancelledError):
        await course.read_task(payload, {})
    assert course.quotes() == [] and len(await course.turns_kept()) == 6
    assert (await course.read_task(payload, {}))[0] == {"waits": "a reading is under way"}
    await course.deliver()
    await _marked(course)


async def test_a_store_that_fails_for_one_quote_loses_neither_the_quote_nor_the_label_that_rests_on_it(course, monkeypatch):
    await _first(course)
    await course.fold()
    commit, seen = course.store.commit, []

    async def falls(*args, **kwargs):
        seen.append(1)
        if len(seen) == 2:
            raise RuntimeError("toy store down")
        return await commit(*args, **kwargs)
    monkeypatch.setattr(course.store, "commit", falls)
    await course.read_task(course.queue.waiting.pop(0)["payload"], {})
    assert len(course.quotes()) == 3 and await course.labels() == {} and len(await course.turns_kept()) == 6
    await course.deliver()
    assert sorted(course.quotes()) == sorted([("G01", "right", ONE), ("G01", "right", TWO), ("G02", "right", "Caja roja."),
                                              ("G03", "wrong", "Línea tres mala.")])
    assert (await course.labels())["G01:writing"] == {"value": "known_paper"} and await course.turns_kept() == []


async def test_a_lesson_of_a_units_plan_is_not_read(kit_db):
    course = await Course(kit_db).begin(LINES)
    await course.wrote((await course.turn()).coaching("start", *WEEK))
    await course.says("Toy start.", action="open")
    await course.says(ONE)
    await course.fold()
    assert await course.turns_kept() == [] and course.queue.waiting == [] and await course.store.talk_read(USER, SLUG) is None


async def test_switched_off_the_fold_does_what_it_did_before_there_was_a_hook(kit_db):
    left = []
    for hook in (True, False):
        course = await Course(kit_db, hook).intake()
        course.on = False
        await _first(course)
        await course.fold()
        assert course.queue.waiting == [] and course.model.messages == []
        session = (await course.host.projects.get_project(USER, SLUG)).session.model_dump(exclude={"generation_key"})
        files = {name: course.host.store.live_text(USER, f"projects/{SLUG}/{name}")
                 for name in ("state.md", "log.md", "archive/2027-03/0.md")}
        assert all(files.values())
        left.append((await course.turns_kept(), session, files, {name: dict(course.kit.raw(name)) for name in (
            "coaching_current", "coaching_evidence", "coaching_values", "coaching_sittings")}))
    assert left[0] == left[1] and left[0][0] == [] and "_talk_read" not in left[0][3]["coaching_current"]
