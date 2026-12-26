"""The whole path of what a Learning course's fold writes (COACHING_PLATFORM_RFC §5.7 hooks 8 and 9): the fold task's own
delivery over the project's stored turns, the kernel's writer and store, and Learning's half as composition builds it, so
that what the fold's answer asks for ends in the course's files and record, or in the log with its reason. The answer is a
script; everything after it is what runs. Every value is a marker."""
import json
import logging
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import (
    ServicesDeps, TypeEntry, coaching_fold_records, coaching_fold_writes, coaching_folds, learning_fold, learning_services)
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.fold_writes import Refusal
from src.domain.project import ProjectTurnDraft, TurnKind
from src.domain.project_fold import parse_fold_output
from src.services.coaching.fold_writes import NOT_TYPED
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.project_fold_files import ProjectFoldFiles
from src.services.project_fold_task import FoldSideServices, ProjectFoldTask
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.learning_kit import PACKAGES
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LINES, LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
from tests.unit.services.test_project_fold_task import _success

WORDS_FILE = f"projects/{SLUG}/words.md"
TALK = (                                                            # his words, the tutor's answer, how his words came
    ("Tengo una frase uno aquí.", "Bien. Di: frase dos. Vale, toy pregunta?", False),
    ("frase dos", "Vale.", False),
    ("frase tres", "Vale.", True),
    ("caja roja y caja verde", "Vale.", False))


def _asked(turn, kind, quote, **fields):
    return {"turn": turn, "kind": kind, "quote": quote, "why": "toy reason", **fields}


ASKED = [
    _asked(1, "result", "frase uno", word="W1", result="pass"),
    _asked(2, "result", "frase dos", word="W2", result="pass"),                 # read a message earlier
    _asked(3, "result", "frase tres", word="W3", result="pass"),                # a voice note
    _asked(4, "verdict", "caja", item="G02", verdict="right"),                  # stands there twice
    _asked(1, "heard", "toy pregunta?", meaning="toy sense"),                   # the other person's phrase
    _asked(1, "verdict", "Tengo una frase uno aquí.", item="G01", verdict="right"),     # of a lesson that is over
]


class Course(LessonWorld):
    """A course whose lesson of the second evening was held and closed before its talk is folded, the next morning."""

    async def held(self):
        await self.begin(LINES)
        turn = await self.turn()
        await self.wrote(turn.coaching("start", item("set", attribute="learning:language", value="es")))
        for text in ("frase uno", "frase dos", "frase tres"):
            await self.wrote(self.phrase(turn, text, use="say"))
        self.night()
        turn = await self.turn()
        await self.wrote(turn.lesson("open"))
        start = self.clock.now
        for number, (words, answer, spoken) in enumerate(TALK, start=1):
            at = start + timedelta(minutes=number)
            await self.host.projects.append_turn(USER, SLUG, ProjectTurnDraft(
                kind=TurnKind.OWNER, created_at=at, started_at=at, message_at=at, text=words, answer=answer,
                prompt_text=answer, spoken=spoken), f"talk-{number}")
        self.clock.now = start + timedelta(minutes=10)
        await self.wrote((await self.turn()).lesson("close", ran="yes"))
        self.clock.now += timedelta(hours=14)
        return self

    def task(self, *answers, records=None):
        host, self.requests, scripted = self.host, [], list(answers)
        deps = ServicesDeps(host.projects, host.store, host.guard, records=records)
        reader = ProgrammeReader(self.store, REGISTRY, {"learning": learning_services(deps)})
        folds = coaching_folds(REGISTRY, deps, (TypeEntry("learning", descriptor, learning_services, fold=learning_fold),))

        async def run_fold(user_id, account_id, slug, seqs, blocks, live_state, check=None):
            self.requests.append(blocks)
            output = scripted.pop(0)
            fold = parse_fold_output(json.dumps(output))
            assert not check(fold), check(fold)
            return _success(output)

        async def get_user(user_id):
            return SimpleNamespace(is_active=True, account_id="a1", config=SimpleNamespace(timezone=ZONE))
        return ProjectFoldTask(
            store=host.projects, files=ProjectFoldFiles(host.service, host.store), packages=PACKAGES, run_fold=run_fold,
            user_repo=SimpleNamespace(get_user=get_user), notifications=SimpleNamespace(notify_ui_notice=self._told),
            agent_budget_s=1320, clock=lambda: self.clock.now, monotonic=lambda: 0.0, side=FoldSideServices(
                records=coaching_fold_records(REGISTRY, self.store, reader, folds),
                writes=coaching_fold_writes(REGISTRY, self.store, reader, self.kernel.write, folds),
                writes_at_fold=frozenset(folds)))

    async def _told(self, *args, **kwargs):
        return True

    async def deliver(self, task):
        state = (await self.host.projects.get_project(USER, SLUG)).session
        return await task({"user_id": USER, "slug": SLUG, "trigger": "new", "generation": state.generation, "seq": 4}, {})

    def words_file(self):
        return self.host.store.live_text(USER, WORDS_FILE)


def _answer(asked):
    return {"sections": {"Focus": "Toy focus.", "Next step": "Toy step.", "Handoff": "Toy status."}, "items": [],
            "records": [], "log": [], "keep": [], "off_topic": [], "type_writes": asked}


@pytest.fixture
async def course(kit_db):
    return await Course(kit_db).held()


async def test_what_holds_is_stored_what_does_not_is_refused_with_its_reason_and_the_lesson_stays_as_it_was(course, caplog):
    caplog.set_level(logging.INFO)
    lessons, line, evidence = course.lessons(), course.next_line(), course.evidence()
    assert lessons[-1]["status"] == "closed"
    task, commit = course.task(_answer(ASKED)), course.host.projects.commit_cut

    async def down(*args, **kwargs):
        raise RuntimeError("the instance died")
    course.host.projects.commit_cut = down
    assert (await course.deliver(task))[1] == 503                              # the records landed, the cut did not
    assert "type records asked=6 written=3 already=0 refused=3" in caplog.text
    refused = {r.getMessage().split("item ")[1][0]: r.getMessage().split("not written: ")[1] for r in caplog.records
               if "[CoachingFold]" in r.getMessage() and "not written: " in r.getMessage()}
    assert refused == {"2": Refusal.SHOWN.value, "3": NOT_TYPED, "4": refused["4"]} and "more than once" in refused["4"]

    words, day = course.words_file(), lessons[-1]["on"]
    said = {row.split(" · ")[1]: row for row in words.splitlines() if row.startswith("W")}
    assert f"{day} pass" in said["frase uno"] and "pass" not in said["frase dos"] + said["frase tres"]
    assert "recognise" in said["toy pregunta?"] and day in said["toy pregunta?"]
    [verdict] = [e for e in course.evidence() if e not in evidence]
    assert (verdict["on"], verdict["fields"]["item"], verdict["actor"]) == (day, "G01", "role_agent:fold")
    assert lessons[-1]["opened_at"] < verdict["at"] < lessons[-1]["closed_at"]
    assert (course.lessons(), course.next_line()) == (lessons, line)

    stored, course.host.projects.commit_cut = course.evidence(), commit
    assert (await course.deliver(task))[0]["status"] == "folded"
    assert "type records asked=6 written=0 already=3 refused=3" in caplog.text
    assert course.words_file() == words and course.evidence() == stored
    assert (course.lessons(), course.next_line()) == (lessons, line) and len(course.requests) == 1


async def test_the_fold_is_shown_the_places_and_its_talk(course):
    await course.deliver(course.task(_answer([])))
    [blocks] = course.requests
    places, _, facts = blocks["type_records"].partition("EVERY FACT CODE COUNTS")
    assert facts and "W1" in places and "frase uno" in places


def _of_record(record, kind, **fields):
    return {"record": record, "kind": kind, "why": "toy reason", **fields}


async def test_what_the_record_holds_wrong_is_shown_put_right_and_neither_applied_nor_asked_twice(course, caplog):
    """The lesson is over and its line judged: ids given now change what is asked of the course and neither of those."""
    caplog.set_level(logging.INFO)
    turn = await course.turn("Línea uno y línea dos. Línea tres.")
    await course.wrote(turn.coaching("sitting", *(
        item("observe", kind="learning:error", quote=quote, fields={"skill": "writing"}, note="toy slip")
        for quote in ("Línea uno y línea dos.", "Línea tres.", "línea dos")),
        item("observe", kind="learning:verdict", quote="Línea uno", fields={"item": "G02", "skill": "writing", "verdict": "right"})))
    first, second, third, right = (e["id"] for e in course.evidence()[-4:])
    lessons, line, asked = course.lessons(), course.next_line(), [
        _of_record(first, "split", into=[{"item": "G01", "note": "one"}, {"note": "two"}]),
        _of_record(second, "leave", answer="no_id_fits"),
        _of_record(third, "correct", item="G02"),
        _of_record("G02:writing", "label", value="known_use", cites=[right]),
        {**_asked(1, "fact", "una frase uno"), "about": "interests"}]
    task = course.task(_answer(asked), records=course.store)
    commit = course.host.projects.commit_cut

    async def down(*args, **kwargs):
        raise RuntimeError("the instance died")
    course.host.projects.commit_cut = down
    assert (await course.deliver(task))[1] == 503
    shown = course.requests[0]["type_records"]
    assert all(f"a mistake without an id · {n} · " in shown for n in (first, second, third)) and "THE COURSE'S ITEMS UP TO" in shown
    assert "type records asked=5 written=4 already=0 refused=1" in caplog.text and Refusal.MISSED_SINCE.value in caplog.text
    assert "left=1 (mistake 1)" in caplog.text
    fields = [(e["fields"].get("item"), e.get("supersedes")) for e in course.evidence() if e.get("supersedes")]
    assert sorted(fields, key=str) == sorted([("G01", first), (None, first), ("G02", third)], key=str)
    assert (course.lessons(), course.next_line()) == (lessons, line)

    stored, course.host.projects.commit_cut = course.evidence(), commit
    assert (await course.deliver(task))[0]["status"] == "folded"
    assert "type records asked=5 written=0 already=4 refused=1" in caplog.text and course.evidence() == stored
