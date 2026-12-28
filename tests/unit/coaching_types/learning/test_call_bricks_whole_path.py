"""The bricks of a sent call, end to end (COACHING_PLATFORM_RFC §5.6.2, `call_bricks.py`): an assessment's call read before its
review, over the project's stored turns, the kernel's writer and store, and Learning's half of the fold as composition builds
it; and what the review of a lesson's call moves. The readers' answers and the review's run are scripts; everything between them
is what runs. Every value is a marker."""
from datetime import date, timedelta
from functools import partial
from types import SimpleNamespace

import pytest

from src.composition.coaching_checker_setup import build_call_bricks_reader
from src.composition.coaching_setup import ServicesDeps, learning_fold, learning_services
from src.composition.project_fold_setup import archive_text
from src.domain.agent import AgentResponse
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching_types.learning.call_marks import READ_WAITS_S, Mark
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.kept_call import CallTask, with_sheet, with_task
from src.domain.workspace import WorkspaceDeleteMeta
from src.services.coaching.day_talk import DayTalk
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching_types.learning.call_bricks import CallBricks
from src.services.coaching_types.learning.call_read_task import CALL_READ_TASK, CallReads, CallReadTask, queue_call_read
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord
from src.services.coaching_types.learning.tutor_call_review_task import TutorCallReviewTask
from src.services.coaching_types.learning.tutor_call_service import queue_review
from src.services.project_fold_files import ProjectFoldFiles
from src.services.task_dispatch_service import TaskDispatchService
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import EVENING, LINES
from tests.unit.coaching_types.learning.test_acquaintance import WEEK
from tests.unit.coaching_types.learning.test_assessment_read_whole_path import Course, entry
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import evening
from tests.unit.coaching_types.learning.test_call_review_again import DONE, Queue, Runs
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

NAME = "call-2027-03-08-1900-0a1b2c3d.md"
PATH = f"projects/{SLUG}/calls/{NAME}"
FIRST = {"user_id": USER, "slug": SLUG, "path": PATH}
TALK = (("", "Di: Caja roja."), ("Línea uno de prueba.", "Vale."), ("Caja roja. Línea dos de prueba.", "Vale."),
        ("Línea tres mala.", "Caja verde."), ("Caja azul.", "Vale."))
MARKS = (Mark(1, "no", "nothing", (), "nothing"),)
RIGHT_WHOLE = entry("G01", "right", "whole", ("Línea uno de prueba.", "right", 1), ("Línea dos de prueba.", "right", 2))
ONE_SIDE = entry("G02", "right", "part", ("Caja azul.", "right", 4), missing="toy corner")
READ_OFF = entry("G04", "right", "part", ("Caja roja.", "right", 2), missing="toy")
WRONG = entry("G03", "wrong", "part", ("Línea tres mala.", "wrong", 3), missing="toy")
LABELS = {"G01:speaking": {"value": "said_right"},
          "G02:speaking": {"value": "in_part", "check": "not seen yet: toy corner"}, "G03:speaking": {"value": "unknown"}}
VERDICTS = [("G01", "right", "Línea uno de prueba."), ("G01", "right", "Línea dos de prueba."),
            ("G02", "right", "Caja azul."), ("G03", "wrong", "Línea tres mala.")]


class Model:
    """The agent factory: each request answers the script's bricks on its list, or fails."""

    def __init__(self):
        self.bricks, self.texts, self.readings, self.fails = [], [], [], lambda text: False

    async def build_coaching_call_reader_agent(self, user_id, reading):
        self.readings.append(reading)
        return SimpleNamespace(process=self.process)

    async def process(self, message):
        text = message.payload["text"]
        self.texts.append(text)
        if self.fails(text):
            return AgentResponse.failure(task_id="toy", agent_id="toy", error="toy provider down")
        return AgentResponse.success(task_id="toy", agent_id="toy", result={
            "bricks": [b for b in self.bricks if f"- {b['id']} · " in text]})


async def _nothing(turn, run):
    return None


class Calls:
    """The course, its call's file, and the two tasks of a sent call."""

    def __init__(self, course, marks=MARKS, play=_nothing):
        self.course, self.model, self.queue, self.marks = course, Model(), Queue(), marks
        self.files, self.runs = InMemoryWorkspaceStore(), Runs(course, play, [DONE])
        host = course.host

        def clock():
            return course.clock.now
        deps = ServicesDeps(host.projects, host.store, host.guard, records=course.store)
        reader = ProgrammeReader(course.store, REGISTRY, {"learning": learning_services(deps)})
        day = DayTalk(host.projects, course.store, REGISTRY, reader.read, archive_text(ProjectFoldFiles(host.service, host.store)), clock)
        self.bricks = CallBricks(learning_fold(deps, LEARNING).brick_sources(), day, build_call_bricks_reader(self.model),
                                 course.kernel.write, self._kept, clock)
        dispatch = TaskDispatchService(self.queue)

        async def cutoff(user_id, slug):
            return 4
        self.record = TutorCallRecord(course.store.evidence_since, course.kernel.write, clock=clock)
        parts = dict(users=SimpleNamespace(get_user=course._user), projects=host.projects, workspace=self.files, course_cutoff=cutoff,
                     call_record=self.record, clock=clock)
        self.read_task = CallReadTask(
            **parts, reads=CallReads(self._ask, self._language, lambda: True, self.bricks),
            queue_review=partial(queue_review, dispatch, 1800), queue_read=partial(queue_call_read, dispatch))
        self.review_task = TutorCallReviewTask(**{**parts, "users": SimpleNamespace(get_user=self._reviewed_user)},
                                               notification_service=self.runs, ensure_agents=self._language, recount=self.bricks.recount)

    async def _kept(self, user_id, path):
        try:
            return (await self.files.read(user_id, path)).data.decode()
        except FileNotFoundError:
            return None

    async def _reviewed_user(self, user_id):
        return SimpleNamespace(user_id=USER, is_active=True, account_id="a1", config=SimpleNamespace(timezone=ZONE))

    async def _ask(self, *given):
        if isinstance(self.marks, Exception):
            raise self.marks
        return self.marks

    async def _language(self, *given):
        return "Spanish"

    def sent(self, text):
        self.files.seed(USER, PATH, text, origin="tutor_call")
        self.course.clock.now = max(self.course.clock.now, EVENING + timedelta(hours=1, minutes=20))
        return self

    async def read(self, retry=0, **more):
        return (await self.read_task({**FIRST, "attempt": 1, **more}, {
            "X-Cloudtasks-Taskname": "toy", "X-Cloudtasks-Taskretrycount": str(retry)}))[0]["status"]

    async def reviewed(self):
        return await self.review_task(dict(FIRST), {"X-Cloudtasks-Taskname": "toy", "X-Cloudtasks-Taskretrycount": "0"})

    def queued(self):
        return [(kind, body.get("left"), delay) for kind, body, delay, _ in self.queue.tasks]


def _text(talk=TALK, measure=Measure.INTAKE):
    text = render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry(*said) for said in talk])
    return with_task(text, CallTask("Toy task", None, measure))


@pytest.fixture
async def intake(kit_db):
    course = await Course(kit_db).intake()
    await course.says("Toy hello.")
    return course


@pytest.fixture
def calls(intake):
    calls = Calls(intake).sent(_text())
    calls.model.bricks = [RIGHT_WHOLE, ONE_SIDE, WRONG, READ_OFF]
    return calls


async def test_the_map_of_speaking_is_filled_from_the_call_before_its_review(calls):
    assert await calls.read() == "read"
    assert calls.course.quotes() == VERDICTS and await calls.course.labels() == LABELS
    held = [e for e in calls.course.evidence() if e["evidence_kind"] == "learning:verdict"]
    assert {(e["fields"]["skill"], e["source"]["kind"], e["source"]["file"], e["actor"], e["on"]) for e in held} == {
        ("speaking", "file_quote", PATH, "code", "2027-03-08")}
    assert calls.queued() == [("tutor_call_review", None, 0)] and calls.queue.tasks[0][1]["marks"]
    assert all(r.in_a_hurry for r in calls.model.readings) and all("# The call\nTUTOR: Di: Caja roja." in t for t in calls.model.texts)
    assert "learner: Toy hello.\n\ncoach: Vale." in calls.model.texts[0]
    assert "THE LAST CALL REVIEWED" not in (await calls.course.turn()).note            # nobody has reviewed it yet
    assert await calls.record.held(USER, SLUG, PATH, date(2027, 3, 8)) == ()


async def test_a_repeated_delivery_asks_nothing_and_a_repeated_reading_writes_nothing_twice(calls):
    await calls.read()
    asked = len(calls.model.texts)
    assert await calls.read(retry=1) == "not_read" and len(calls.model.texts) == asked
    assert calls.queued()[-1] == (CALL_READ_TASK, None, READ_WAITS_S[0])
    assert await calls.read(attempt=2) == "read"
    assert calls.course.quotes() == VERDICTS and await calls.course.labels() == LABELS


async def test_what_the_coach_wrote_in_the_chat_that_day_is_not_the_learners_even_after_a_fold(intake):
    await intake.says("Toy noon.", answer="Di: Línea uno de prueba.")
    await intake.fold()
    assert await intake.turns_kept() == []
    intake.clock.now = EVENING + timedelta(hours=1, minutes=5)
    calls = Calls(intake).sent(_text())
    calls.model.bricks = [RIGHT_WHOLE, ONE_SIDE]
    late = await _late(intake, "Di: Caja azul.")
    assert late > EVENING + timedelta(hours=1)                      # written after the call began: it takes nothing away
    assert await calls.read() == "read"
    assert calls.course.quotes() == [("G01", "right", "Línea dos de prueba."), ("G02", "right", "Caja azul.")]
    assert (await intake.labels())["G01:speaking"]["value"] == "in_part"


async def _late(course, answer):
    await course.says("Toy after.", answer=answer)
    return course.clock.now


async def test_a_request_that_fails_leaves_its_bricks_to_the_next_try_which_asks_for_them_alone(calls):
    calls.model.fails = lambda text: "- G01 · " in text
    assert await calls.read() == "not_read"
    [(review, _, _), (again, left, wait)] = calls.queued()
    assert (review, again, wait) == ("tutor_call_review", CALL_READ_TASK, READ_WAITS_S[0]) and calls.queue.tasks[0][1]["marks"]
    assert "G01" in left and "marks" not in left and len(calls.model.texts) > 1
    calls.model.fails = lambda text: False
    calls.model.texts.clear()
    assert await calls.read(attempt=2, left=left) == "read"
    assert len(calls.model.texts) == 1 and len(calls.queue.tasks) == 2       # no second review, no further try
    assert sorted(calls.course.quotes()) == sorted(VERDICTS) and await calls.course.labels() == LABELS


async def test_neither_reading_harms_the_other_or_the_review(calls):
    calls.marks = RuntimeError("toy provider down")
    assert await calls.read() == "not_read"
    assert calls.queued() == [("tutor_call_review", None, 0), (CALL_READ_TASK, ["marks"], READ_WAITS_S[0])]
    assert await calls.course.labels() == LABELS
    calls.marks, calls.model.fails = MARKS, lambda text: True
    asked = len(calls.model.texts)
    assert await calls.read(attempt=2, left=["marks"]) == "read" and len(calls.model.texts) == asked


async def test_a_day_whose_chat_is_not_at_hand_is_tried_again_and_costs_no_request(calls, monkeypatch):
    async def none(user_id, slug):
        return None
    monkeypatch.setattr(calls.course.host.projects, "load_session", none)
    assert await calls.read() == "not_read"
    assert calls.queued() == [("tutor_call_review", None, 0), (CALL_READ_TASK, ["bricks"], READ_WAITS_S[0])]
    assert calls.model.texts == [] and calls.course.quotes() == []


async def test_a_store_that_fails_for_one_quote_loses_neither_it_nor_the_labels(calls, monkeypatch):
    calls.marks = ()
    commit, seen = calls.course.store.commit, []

    async def falls(*args, **kwargs):
        seen.append(1)
        if len(seen) == 2:
            raise RuntimeError("toy store down")
        return await commit(*args, **kwargs)
    monkeypatch.setattr(calls.course.store, "commit", falls)
    assert await calls.read() == "not_read" and await calls.course.labels() == {}
    assert calls.queued()[-1] == (CALL_READ_TASK, ["bricks"], READ_WAITS_S[0])
    assert await calls.read(attempt=2, left=["bricks"]) == "read"
    assert sorted(calls.course.quotes()) == sorted(VERDICTS) and await calls.course.labels() == LABELS


@pytest.mark.parametrize("measure", [None, Measure.CHECK])
async def test_a_call_of_no_assessment_is_not_read_for_its_bricks(intake, measure):
    calls = Calls(intake).sent(_text(measure=measure))
    assert await calls.read() == "read" and calls.model.texts == [] and calls.course.quotes() == []


async def test_a_second_call_brings_the_other_side_and_the_brick_is_whole(calls):
    await calls.read()
    calls.course.night()
    calls.course.clock.now += timedelta(hours=2)
    name = f"projects/{SLUG}/calls/call-2027-03-09-1900-0a1b2c3e.md"
    calls.files.seed(USER, name, _text((("", "Vale."), ("Caja gris.", "Vale."))), origin="tutor_call")
    calls.model.texts.clear()
    calls.model.bricks = [entry("G02", "right", "whole", ("Caja gris.", "right", 1))]
    assert await calls.read(path=name) == "read"
    asked = "\n".join(calls.model.texts)
    assert "Toy hello" not in asked and "# The chat of that day" not in asked         # yesterday's
    assert 'earlier: in_part · "Caja azul." (right)' in asked and "- G01 · " not in asked
    assert (await calls.course.labels())["G02:speaking"] == {"value": "said_right"}


@pytest.mark.parametrize("gone", [False, True])
async def test_what_lelik_said_in_an_earlier_call_of_that_day_is_not_the_learners(calls, gone):
    """The call broke off and was dialled again: his line of the first was read, unless its file is gone."""
    await calls.read()
    before = len(calls.course.quotes())
    calls.files.seed(USER, PATH, _text((*TALK, ("Vale.", "Di: Caja negra."))), origin="tutor_call")
    again = f"projects/{SLUG}/calls/call-2027-03-08-1910-0a1b2c3e.md"
    calls.files.seed(USER, again, _text((("", "Hola."), ("Caja negra.", "Vale."), ("Caja gris.", "Vale."))), origin="tutor_call")
    calls.model.bricks = [entry("G02", "right", "part", ("Caja negra.", "right", 1), ("Caja gris.", "right", 2), missing="toy corner")]
    if gone:
        await calls.files.delete(USER, PATH, (await calls.files.read(USER, PATH)).entry.generation, WorkspaceDeleteMeta(deleted_by="toy"))
    calls.model.texts.clear()
    assert await calls.read(path=again) == "read"
    assert ("Lelik: Di: Caja negra." in calls.model.texts[0]) is not gone
    assert [words for _, _, words in calls.course.quotes()[before:]] == (["Caja negra.", "Caja gris."] if gone else ["Caja gris."])


async def test_a_mistake_the_review_finds_in_the_very_same_words_is_still_named_to_the_next_lesson(intake):
    async def play(turn, run):
        await intake.wrote(turn.lesson("record", evidence=[
            {"kind": "sample", "quote": "Caja azul", "fields": {"skill": "speaking", "help": "alone"}},
            _said("G03", "wrong", "Línea tres mala."), _said("G04", "wrong", "Vale")]))
    calls = Calls(intake, play=play).sent(_text((*TALK, ("Vale", "Vale."))))
    calls.model.bricks = [RIGHT_WHOLE, WRONG]
    await calls.read()
    assert await calls.reviewed() == ({"status": "reviewed"}, 200)
    assert len([q for q in intake.quotes() if q[0] == "G03"]) == 1             # the kernel holds it once, as code wrote it
    assert 'G04 "Vale", G03 "Línea tres mala."' in (await intake.turn()).note


# -------------------------------------------------------------------- the review of a lesson's call


def _said(brick, mark, quote):
    return {"kind": "verdict", "quote": quote, "fields": {"item": brick, "skill": "speaking", "verdict": mark}}


async def _lesson_call(kit_db, *evidence, labels):
    course = await Course(kit_db).begin(LINES)
    await course.wrote((await course.turn()).coaching("start", *WEEK))
    sheet = await evening(course, "G02", "G03")
    await course.wrote((await course.turn()).coaching("unit_plan", *(
        item("set", attribute="learning:item_label", key=f"{brick}:speaking", why="correction: toy", **fields)
        for brick, fields in labels.items())))

    async def play(turn, run):
        await course.wrote(turn.lesson("record", evidence=list(evidence)))
    text = render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry(*said) for said in TALK])
    return Calls(course, play=play).sent(with_sheet(text, sheet))


async def test_the_review_of_a_lessons_call_moves_the_labels_that_are_there_and_makes_none(kit_db):
    calls = await _lesson_call(
        kit_db, _said("G01", "wrong", "Línea tres mala"), _said("G02", "right", "Caja azul"), _said("G03", "right", "Línea dos de prueba"),
        labels={"G01": {"value": "said_right"}, "G02": {"value": "unknown"}})
    assert await calls.reviewed() == ({"status": "reviewed"}, 200)
    labels = {k: v for k, v in (await calls.course.labels()).items() if k.endswith(":speaking")}
    assert labels == {"G01:speaking": {"value": "unknown", "next_check": date(2027, 3, 12)}, "G02:speaking": {"value": "in_part"}}
    assert calls.model.texts == []


async def test_labels_that_cannot_be_counted_anew_cost_the_review_nothing(kit_db, monkeypatch, caplog):
    calls = await _lesson_call(kit_db, _said("G02", "right", "Caja azul"), labels={"G02": {"value": "unknown"}})
    monkeypatch.setattr(calls.bricks, "_day", None)
    assert await calls.reviewed() == ({"status": "reviewed"}, 200)
    assert "not counted anew" in caplog.text

