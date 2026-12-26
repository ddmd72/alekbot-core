"""The end of a lesson that nobody ended, written at the fold (`fold_end.py`, `services/coaching/fold_ends.py`;
COACHING_PLATFORM_RFC §5.7): the fold task's own delivery once the learner is quiet, the kernel's close under the line rule, the
homework kept and given by the task of the kept texts. The fold's answer is a script; everything after it is what runs. Every
value is a marker."""
import json
import logging
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import (ServicesDeps, TypeEntry, coaching_fold_records, coaching_fold_writes, coaching_folds,
                                            learning_fold, learning_services)
from src.domain.coaching.api import FoldItem, FoldTurn, FoldWrite
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.fold_amends import amended
from src.domain.coaching_types.learning.fold_end import END_GAP, HOMEWORK_GAP, End, left, left_text, lesson_end
from src.domain.coaching_types.learning.fold_gaps import Shelf
from src.domain.coaching_types.learning.fold_places import fold_places
from src.domain.coaching_types.learning.fold_writes import ALREADY, Refusal
from src.domain.project import ProjectTurnDraft, TurnKind
from src.domain.project_fold import parse_fold_output
from src.domain.project_post import ProjectPost
from src.services.coaching.fold_ends import LATER_SITTING, NO_QUEUE, NO_SITTING, NOT_QUIET, TEXT_NOT_TAKEN, FoldEnds
from src.services.coaching.fold_writes import NO_ENDS
from src.services.coaching.kept_text_task import KeptTextTask
from src.services.coaching.kept_texts import KeptTexts
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching_types.learning.fold_writes import LearningFold
from src.services.project_fold_files import ProjectFoldFiles
from src.services.project_fold_task import FoldSideServices, ProjectFoldTask
from tests.support.coaching_store_kit import SLUG, USER, at, sitting
from tests.support.fold_talk_kit import THINGS, evidence, talk
from tests.support.learning_kit import DAY, PACKAGES, lesson
from tests.unit.coaching.day_world import RecordingDispatch
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, LINES, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
from tests.unit.services.test_project_fold_task import _success

MESSAGE = "Toy task one.\nSend the answer here."
BOTH = {"homework_message": MESSAGE, "call_sheet": ANY_SHEET}          # what the end of a lesson that owes its call brings
WORK = ({**LINES[0], "homework": "Toy task of the line"}, *LINES[1:])


def _end(record, **fields):
    return {"record": record, "kind": "lesson_end", "why": "left without a word", **fields}


class Queue(RecordingDispatch):
    async def enqueue_worker_task(self, task_type, payload, delay_seconds=0, **more):
        name = await super().enqueue_worker_task(task_type, payload, delay_seconds, **more)
        self.calls[-1]["delay"] = delay_seconds
        return name


class Course(LessonWorld):
    """A course whose talk is folded once the learner is quiet, with the parts composition gives the fold."""

    def __init__(self, kit_db):
        super().__init__(kit_db)
        self.dispatch, self.posted, self.requests, self.answers, self.on = Queue(), [], [], [], True
        self.texts = KeptTexts(self.dispatch, self.store, clock=self.clock)
        deps = ServicesDeps(self.host.projects, self.host.store, self.host.guard, records=self.store)
        reader = ProgrammeReader(self.store, REGISTRY, {"learning": learning_services(deps)})
        folds = coaching_folds(REGISTRY, deps, (TypeEntry("learning", descriptor, learning_services, fold=learning_fold),))
        users = SimpleNamespace(get_user=self._user)
        self.fold = ProjectFoldTask(
            store=self.host.projects, files=ProjectFoldFiles(self.host.service, self.host.store), packages=PACKAGES,
            run_fold=self._run_fold, user_repo=users, notifications=SimpleNamespace(notify_ui_notice=self._told),
            agent_budget_s=1320, clock=lambda: self.clock.now, monotonic=lambda: 0.0, side=FoldSideServices(
                records=coaching_fold_records(REGISTRY, self.store, reader, folds),
                writes=coaching_fold_writes(REGISTRY, self.store, reader, self.kernel.write, folds,
                                            FoldEnds(self.store, self.kernel.sittings, self.texts.keep)),
                writes_at_fold=frozenset(folds), writes_on=lambda: self.on))
        self.look = KeptTextTask(users, self.host.projects, self.store, REGISTRY, self.texts, self._post, clock=self.clock)
        self.meanwhile = None

    async def _user(self, user_id):
        return SimpleNamespace(is_active=True, account_id="a1", config=SimpleNamespace(timezone=ZONE))

    async def _told(self, *args, **kwargs):
        return True

    async def _post(self, user_id, slug, text, *, turn_id, frame):
        self.posted.append(text)
        return ProjectPost.SENT

    async def _run_fold(self, user_id, account_id, slug, seqs, blocks, live_state, check=None):
        self.requests.append(blocks["type_records"])
        if self.meanwhile is not None:
            await self.meanwhile()
        output = {"sections": {"Focus": "Toy focus.", "Next step": "Toy step.", "Handoff": "Toy status."}, "items": [],
                  "records": [], "log": [], "keep": [], "off_topic": [], "type_writes": self.answers.pop(0)}
        assert not check(parse_fold_output(json.dumps(output)))
        return _success(output)

    async def says(self, words):
        """A message of theirs, answered: the turn's run, and the turn as the project keeps it."""
        now = self.clock.now
        turn = await self.turn(words)
        await self.host.projects.append_turn(USER, SLUG, ProjectTurnDraft(
            kind=TurnKind.OWNER, created_at=now, started_at=now, message_at=now, text=words, answer="Toy answer.",
            prompt_text=words, spoken=False), f"t-{self.turns}")
        return turn

    async def evening(self, hours=0.0):
        """A lesson opened and answered in, and then nothing more of theirs."""
        await self.begin(WORK)
        await self.host.projects.set_bound_channel(USER, SLUG, "C_TOY")
        turn = await self.turn()
        await self.wrote(turn.coaching("start", item("set", attribute="learning:language", value="es"),
                                       item("set", attribute="availability", key="window", value="18:30")))
        self.clock.now += timedelta(hours=hours)
        await self.wrote((await self.says("Toy hello, toy start.")).lesson("open"))
        await self.says("Línea uno de prueba.")
        await self.wrote((await self.says("Línea dos, toy tired.")).lesson(
            "record", evidence=[verdict("G02", quote="Línea dos")]))
        self.id = self.lessons()[-1]["id"]
        return self

    async def quiet(self, *asked, hours=1.75, trigger="idle"):
        self.clock.now += timedelta(hours=hours)
        self.answers.append(list(asked))
        state = (await self.host.projects.get_project(USER, SLUG)).session
        return await self.fold({"user_id": USER, "slug": SLUG, "trigger": trigger, "generation": state.generation,
                                "seq": state.last_owner_seq}, {})

    async def due(self):
        """The last look the queue holds, run at its hour."""
        call = self.dispatch.calls[-1]
        self.clock.now += timedelta(seconds=call["delay"])
        return (await self.look(call["payload"], {}))[0]


@pytest.fixture
async def course(kit_db):
    return await Course(kit_db).evening()


# ----------------------------------------------------------------------------- the whole path


@pytest.mark.parametrize("owes_call", [True, False])
async def test_a_lesson_nobody_ended_is_closed_cut_short_and_its_homework_reaches_them_once(course, caplog, owes_call):
    """`owes_call`: False, a lesson from before calls were owed, whose homework is the one its line names."""
    caplog.set_level(logging.INFO)
    if not owes_call:
        course.of_before()
    said = {"turn": 2, "kind": "verdict", "quote": "Línea uno de prueba.", "why": "toy", "item": "G01", "verdict": "right"}
    asked = BOTH if owes_call else {"homework_message": MESSAGE}
    assert (await course.quiet(_end(course.id, **asked), said))[0]["status"] == "folded"
    [shown] = course.requests
    assert f"was not ended · {course.id} · " in shown
    assert ('"Toy task of the line"' in shown, "`call_sheet` is what Lelik plays from" in shown) == (not owes_call, owes_call)
    assert "has no homework on record, and its line names some" not in shown                 # no errand beside it
    lesson_ = course.lessons()[-1]
    assert (lesson_["status"], lesson_["closed_by"], lesson_["outcome"]) == ("closed", "fold", "partial")
    assert (lesson_["record"]["ran"], lesson_["record"]["stopped_words"]) == ("cut_short", "left without a word")
    assert sorted(lesson_["record"]["items"]) == ["G01", "G02"]                              # the fold's own answer counts
    assert course.next_line() == "u1:l1" and "homework" not in lesson_["record"]
    assert (lesson_["kept_text"]["text"], lesson_["kept_text"]["by_day"]) == (MESSAGE, True)
    assert "asked=1 (end 1) written=1 (end 1)" in caplog.text
    note = (await course.turn("")).note
    assert "code posts it as a message of its own in the hours of the daily message" in note
    assert await course.due() == {"posted": True, "on_record": True}
    assert course.posted == [MESSAGE] and course.lessons()[-1]["record"]["homework"] == MESSAGE
    assert (await course.look(course.dispatch.calls[-1]["payload"], {}))[0] == {"skipped": "nothing_kept"}


async def test_late_at_night_the_homework_waits_for_the_next_days_hours(kit_db):
    course = await Course(kit_db).evening(hours=4)                                          # 22:00 and later in Berlin
    await course.quiet(_end(course.id, **BOTH))
    assert "waits" in await course.due() and not course.posted
    assert await course.due() == {"posted": True, "on_record": True} and course.posted == [MESSAGE]
    assert course.clock.now.astimezone().utctimetuple()[3:5] >= (17, 30)                     # 18:30 in Berlin
    assert course.lessons()[-1]["record"]["homework"] == MESSAGE


async def test_the_same_answer_applied_again_ends_nothing_twice(course):
    commit = course.host.projects.commit_cut

    async def down(*args, **kwargs):
        raise RuntimeError("the instance died")
    course.host.projects.commit_cut = down
    assert (await course.quiet(_end(course.id, **BOTH)))[1] == 503
    stored, course.host.projects.commit_cut = course.lessons(), commit
    assert stored[-1]["closed_by"] == "fold" and stored[-1]["kept_text"]["text"] == MESSAGE
    assert (await course.quiet(hours=0))[0]["status"] == "folded"
    assert course.lessons() == stored and len(course.requests) == 1


async def test_a_close_whose_text_could_not_be_kept_is_asked_for_its_homework_at_the_next_fold(course):
    """A lesson from before calls were owed; the task of a call: `test_fold_writes_the_sheet.py`."""
    course.of_before()
    course.dispatch.fail = True
    await course.quiet(_end(course.id, homework_message=MESSAGE))
    assert course.lessons()[-1]["closed_by"] == "fold" and course.lessons()[-1].get("kept_text") is None
    course.dispatch.fail = False
    await course.says("Toy good night.")
    await course.quiet(_end(course.id, homework_message=MESSAGE))
    assert f"has no homework, on record or written · {course.id}" in course.requests[-1]
    assert course.lessons()[-1]["kept_text"]["text"] == MESSAGE


# ----------------------------------------------------------------------------- when nothing is ended


async def test_a_message_that_came_while_the_fold_was_made_keeps_the_lesson_open(course):
    async def back():
        await course.says("Toy once more.")
    course.meanwhile = back
    await course.quiet(_end(course.id, **BOTH))
    assert course.lessons()[-1]["status"] == "open" and not course.dispatch.calls


async def test_a_message_the_project_has_not_stored_yet_keeps_the_lesson_open_in_the_close_itself(course, caplog):
    caplog.set_level(logging.INFO)

    async def back():
        await course.turn("Toy once more.")                    # its run has begun: the lesson counted it, the talk lacks it
    course.meanwhile = back
    await course.quiet(_end(course.id, **BOTH))
    assert course.lessons()[-1]["last_message"] == "t-7" and "written=0 left=0 refused=1" in caplog.text
    assert "changed while this was written" in caplog.text                       # the close's own refusal, not the item's
    assert course.lessons()[-1]["status"] == "open" and not course.dispatch.calls


@pytest.mark.parametrize("owes_call", [True, False])
@pytest.mark.parametrize("trigger", ["ceiling", "new"])
async def test_a_fold_in_the_middle_of_a_lesson_is_asked_for_no_end_and_makes_none(course, trigger, owes_call):
    if not owes_call:
        course.of_before()
    await course.quiet(_end(course.id, **BOTH), trigger=trigger)
    assert "lesson_end" not in course.requests[0] and course.lessons()[-1]["status"] == "open"
    # The homework a line names is of a lesson that has no call; one that has is never told of another.
    assert ("has no homework on record, and its line names some" in course.requests[0]) is not owes_call


@pytest.mark.parametrize("owes_call", [True, False])
async def test_with_the_writing_switched_off_nothing_is_ended_and_the_homework_of_a_line_is_an_errand(course, owes_call):
    course.on = False
    if not owes_call:
        course.of_before()
    await course.quiet(_end(course.id, **BOTH))
    assert "lesson_end" not in course.requests[0] and course.lessons()[-1]["status"] == "open"
    assert ("has no homework on record, and its line names some" in course.requests[0]) is not owes_call


async def test_a_lesson_passed_over_ends_with_its_day_and_its_homework_is_asked_for_again(course, caplog):
    """A lesson from before calls were owed; that no word of theirs stands for a call's task: `test_fold_writes_the_sheet.py`."""
    course.of_before()
    caplog.set_level(logging.INFO)
    await course.quiet()
    assert "skipped=" in caplog.text and course.lessons()[-1]["status"] == "open"
    course.night()
    await course.says("Toy hello again.")
    assert course.lessons()[-1]["closed_by"] == "day_end"
    await course.quiet(_end(course.id, homework_message="None: toy tired"))                  # those words are of the talk before
    assert Refusal.NOT_THEIR_WORD.value in caplog.text and "homework" not in course.lessons()[-1]["record"]
    await course.says("No toy task for me today.")
    await course.quiet(_end(course.id, homework_message="none: no toy task for me"))
    assert course.lessons()[-1]["record"]["homework"] == "none: no toy task for me"
    assert course.lessons()[-1]["closed_by"] == "day_end" and not course.dispatch.calls
    await course.says("Toy fine.")
    await course.quiet()
    assert "lesson_end" not in course.requests[-1]


async def test_a_gap_left_with_a_reason_is_not_asked_about_again(course):
    await course.quiet({"record": course.id, "kind": "leave", "answer": "not_sure", "why": "toy pause"})
    await course.says("Toy going on.")
    await course.quiet()
    assert "was not ended" not in course.requests[-1] and course.lessons()[-1]["status"] == "open"


# ----------------------------------------------------------------------------- what is asked and what is taken


def _open(day=DAY, **more):
    return replace(sitting(1, day, box="learning:lesson"), **more)


def _talk(*turns, held=None, closed=(), proof=(), **over):
    known = talk(*(turns or [("toy hello", "Toy fine."), ("toy again", "Toy fine.")]), recent_sittings=tuple(closed), **over)
    facts = replace(known.facts, standing=replace(known.facts.standing, sittings=(held,) if held is not None else ()))
    return replace(known, facts=facts, evidence=tuple(proof), quiet=True)


def _item(of, **fields):
    named = fields.pop("record", "")
    return FoldItem(FoldWrite(1, 0, "lesson_end", "", fields.pop("why", "toy reason"), fields, named), FoldTurn(0, "", at(DAY)), "", DAY,
                    of, None)


def test_the_last_lesson_that_was_held_is_asked_about_and_no_other():
    answer = evidence("ev-1", "verdict", "toy")
    assert left(_talk()) is None
    assert left(_talk(held=_open(opened_at=at(DAY, 9)))) is None                         # nothing of theirs is in it
    assert left(_talk(held=_open(opened_at=at(DAY, 1)))).open                             # they wrote after it opened
    assert left(_talk(held=_open(opened_at=at(DAY, 9)), proof=[answer])).owed
    assert left(replace(_talk(held=_open(opened_at=at(DAY, 1))), quiet=False)) is None
    assert left(_talk(held=replace(_open(opened_at=at(DAY, 1)), box="learning:practice"))) is None
    done = lesson(DAY, words=("W1",))
    assert (left(_talk(closed=[done])).open, left(_talk(closed=[done])).owed) == (False, True)
    assert left(_talk(closed=[lesson(DAY, words=("W1",), homework="none: toy")])) is None
    alone = replace(done, origin="fallback", closed_by="day_end")
    assert left(_talk(closed=[alone])) is None
    kept = _open(opened_at=at(DAY, 1), origin="fallback", record={"words": ("W1",)})
    assert left(_talk(held=kept)) is None                                                # code opened it to keep a phrase


def test_what_is_asked_says_whether_homework_is_owed():
    set_ = _open(opened_at=at(DAY, 1), record={"homework": "toy"})
    of = _talk(held=set_)
    assert "homework_message" not in left_text(of, left(of)) and "was not ended" in left_text(of, left(of))
    assert lesson_end(_item(of, record=set_.envelope.id, homework_message=MESSAGE)) == End(
        {"ran": "cut_short", "stopped_words": "toy reason"})                               # nothing is owed: it is not taken
    closed_ = _talk(closed=[lesson(DAY, words=("W1",))])
    assert "homework_message" in left_text(closed_, left(closed_)) and "The plan proposed" not in left_text(closed_, left(closed_))
    assert {END_GAP, HOMEWORK_GAP} == {"end", "homework"}


@pytest.mark.parametrize("fields, taken", [
    ({}, Refusal.FIELDS), ({"homework_message": 5}, Refusal.FIELDS), ({"homework_message": "none"}, Refusal.NOT_THEIR_WORD),
    ({"homework_message": "none: nobody said it"}, Refusal.NOT_THEIR_WORD),
    ({"homework_message": "none: Toy again."}, End({"homework": "none: Toy again."})),
    ({"homework_message": f" {MESSAGE} "}, End({}, MESSAGE))])
def test_the_homework_is_a_whole_message_or_their_own_word(fields, taken):
    done = lesson(DAY, words=("W1",))
    assert lesson_end(_item(_talk(closed=[done]), record=done.envelope.id, **fields)) == taken


def test_a_lesson_not_asked_about_is_refused_and_one_this_fold_ended_is_known():
    assert lesson_end(_item(_talk(), record="toy")) is Refusal.NO_GAP
    ended = replace(lesson(DAY, words=("W1",), homework="toy"), closed_by="fold")
    assert lesson_end(_item(_talk(closed=[ended]), record=ended.envelope.id)) is ALREADY


def test_the_places_leave_the_homework_out_where_it_is_asked_for():
    assert "has no homework on record" not in fold_places(_talk(closed=[lesson(DAY, words=("W1",))]))


# ----------------------------------------------------------------------------- the kernel's half


class _Sittings:
    def __init__(self, answer="toy refusal"):
        self.answer, self.calls = answer, []

    async def close(self, *args, **kwargs):
        self.calls.append(("close", args, kwargs))
        return self.answer

    async def report(self, *args, **kwargs):
        self.calls.append(("report", args, kwargs))
        return self.answer


class _Store:
    def __init__(self, open_=(), since=()):
        self.open, self.since = tuple(open_), tuple(since)

    async def open_sittings(self, user_id, slug):
        return SimpleNamespace(records=self.open)

    async def sittings_since(self, user_id, slug, day):
        return SimpleNamespace(records=self.since)


RUN = SimpleNamespace(user_id=USER, slug=SLUG)


async def _ends(store, of, key, fields=None, text=None, keep=None, answer="toy refusal"):
    return await FoldEnds(store, _Sittings(answer), keep).end(RUN, of, key, "fold", fields or {}, text)


async def test_the_kernel_ends_nothing_for_a_client_who_may_be_back_or_sits_elsewhere():
    mine, later = _open(opened_at=at(DAY, 1)), replace(_open(opened_at=at(DAY, 600)), envelope=replace(sitting(2).envelope, id="toy-2"))
    of = _talk(held=mine, closed=[mine])
    key = mine.envelope.id
    assert (await _ends(_Store([mine]), replace(of, quiet=False), key)).refused == NOT_QUIET
    assert (await _ends(_Store(), _talk(), "toy")).refused == NO_SITTING
    assert (await _ends(_Store([mine, later], [mine, later]), of, key)).refused == LATER_SITTING
    assert (await _ends(_Store([mine], [mine]), of, key)).refused == "toy refusal"
    done = lesson(DAY)
    known = _talk(closed=[done])
    assert (await _ends(_Store((), [done, later]), known, done.envelope.id)).refused == LATER_SITTING
    assert (await _ends(_Store((), [done]), known, done.envelope.id, {"homework": "none"})).refused == "toy refusal"


async def test_a_writer_with_no_way_to_end_a_sitting_refuses_the_end(course, caplog):
    caplog.set_level(logging.INFO)
    course.fold._writes.__self__._ends = None
    await course.quiet(_end(course.id, **BOTH))
    assert NO_ENDS in caplog.text and course.lessons()[-1]["status"] == "open"
    of = _talk(closed=[lesson(DAY, words=("W1",))])
    half = LearningFold(None, _no_rows, THINGS, shelf=lambda programme: _none())
    named = _item(of, record=of.facts.recent_sittings[0].envelope.id, homework_message=MESSAGE)
    assert (await half.write(named)).refused == Refusal.KIND.value


async def _no_rows(*args):
    return ()


async def _none():
    return Shelf()


async def test_a_text_is_kept_once_and_a_refusal_of_the_keeper_is_told():
    done = lesson(DAY)
    of, key, text = _talk(closed=[done]), done.envelope.id, ("homework", MESSAGE)

    async def keep(*args, by_day):
        assert args == (USER, SLUG, key, "homework", MESSAGE) and by_day
        return taken
    assert (await _ends(_Store((), [done]), of, key, text=text)).refused == NO_QUEUE
    taken = False
    assert (await _ends(_Store((), [done]), of, key, text=text, keep=keep)).refused == TEXT_NOT_TAKEN
    taken = True
    assert (await _ends(_Store((), [done]), of, key, text=text, keep=keep)).written == (key,)
    given = replace(done, record={"homework": "toy"})
    assert (await _ends(_Store((), [given]), of, key, text=text, keep=keep)).already


# ----------------------------------------------------------------------------- a label that cites what the same fold put right


async def test_a_label_cites_the_records_that_stand_for_those_the_same_fold_corrected(course, caplog):
    caplog.set_level(logging.INFO)
    turn = await course.says("Línea uno y línea dos. Línea tres.")
    await course.wrote(turn.coaching("sitting", *(item("observe", kind="learning:error", quote=quote, fields={"skill": "writing"},
                                                       note="toy slip") for quote in ("Línea uno y línea dos.", "Línea tres."))))
    mixed, loose = (e["id"] for e in course.evidence()[-2:])
    put_right = [{"record": loose, "kind": "correct", "why": "toy", "item": "G02"},
                 {"record": mixed, "kind": "split", "why": "toy", "into": [{"item": "G01", "note": "one"}, {"item": "G02", "note": "two"}]}]
    label = {"record": "G02:writing", "kind": "label", "why": "toy", "value": "shaky", "cites": [mixed, loose]}
    commit = course.host.projects.commit_cut

    async def down(*args, **kwargs):
        raise RuntimeError("the instance died")
    course.host.projects.commit_cut = down
    assert (await course.quiet(label, *put_right))[1] == 503                                 # the label is asked for first
    assert "type records asked=3 written=3 already=0 refused=0" in caplog.text
    now = {(e["supersedes"], e["fields"].get("item")): e["id"] for e in course.evidence() if e.get("supersedes")}
    [stored] = [v for _, v in course.kit.raw("coaching_values").items() if v.get("attribute") == "learning:item_label"]
    assert sorted(stored["cites"]) == sorted([now[mixed, "G02"], now[loose, "G02"]])
    course.host.projects.commit_cut = commit
    assert (await course.quiet(hours=0))[0]["status"] == "folded"
    assert "type records asked=3 written=0 already=3 refused=0" in caplog.text


def test_a_cited_record_is_followed_to_the_end_of_what_replaced_it():
    of = replace(_talk(), replaced={"ev-1": ("ev-2", "ev-3"), "ev-3": ("ev-4",)})
    assert of.now_of("ev-1") == ("ev-2", "ev-4") and of.now_of("ev-9") == ("ev-9",)

    def judged(of, *cites):
        write = FoldWrite(1, 0, "label", "", "toy", {"value": "shaky", "cites": list(cites)}, "T1:writing")
        return amended(FoldItem(write, FoldTurn(0, "", at(DAY)), "", DAY, of, None), THINGS, Shelf())
    of = replace(of, evidence=(evidence("ev-4", "error", "toy", item="T1", skill="writing"), evidence("ev-2", "error", "toy", skill="writing")))
    assert judged(of, "ev-1", "ev-4").record["cites"] == ["ev-4"]                             # the part about the item, once
    assert judged(of, "ev-2") is judged(of, "ev-9", "ev-1") is judged(of) is Refusal.NOT_CITED
