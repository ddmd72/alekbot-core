"""The first evening of a course, before any call exists (COACHING_PLATFORM_RFC §5.5.2, §5.3.7), on Learning's own
declarations and the kernel's write tool: what the learner types counts for writing and reading, nothing they do in the
chat counts for speaking, and the intake still concludes, with speaking not shown; a call's text gives the speaking
sample later. Learning is not registered, so nothing here runs live. Every value is invented."""
from dataclasses import replace
from datetime import date, timedelta

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import Modality
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.step_at_work import progress
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.summary import render_summary
from src.domain.coaching_types.learning.steps import CALLS_READ, READING_TASKS, WRITING_TASKS
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER
from tests.unit.coaching.write_world import DAY, MORNING, ZONE, Clock, item
from tests.unit.coaching_types.learning.lesson_world import PLACED, TOLD
from tests.unit.coaching_types.learning.test_learning_descriptor import LEARNING, SERVED

TYPED = "Texto de prueba, escrito."
SAID = "Línea uno de prueba.\nLínea dos de prueba."
SKILLS = ("listening", "reading", "speaking", "writing")

CALL_READ = {"task": "Toy task"}


class Course:
    def __init__(self, db) -> None:
        self.db = db
        self.registry = CoachingRegistry.build([TypeRegistration(LEARNING, assets=SERVED)])
        self.store = FirestoreCoachingStore(db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]))
        self.writes = CoachingWriteService(self.store, self.registry, AfterWriteDispatch({}).dispatch, clock=Clock())
        self.turns = 0

    async def write(self, *records, step="intake", **changes):
        self.turns += 1
        run = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=MORNING, origin="chat",
                          turn=TurnRef(f"t-{self.turns}", 1, 0, 1), turn_text=TYPED)
        return await self.writes.write(replace(run, **changes), {"step": step, "records": list(records)})

    async def typed_tasks(self):
        """The intake's tasks of reading and of writing, all tried."""
        for skill, times in (("reading", READING_TASKS), ("writing", WRITING_TASKS)):
            tried = await self.write(*(item("observe", kind="learning:can_do_attempt", fields={
                "can_do": f"toy-can-do-{n}", "skill": skill, "help": "alone"}) for n in range(times)))
            assert not tried.failed, tried.text

    async def calls_read(self):
        """The intake's calls, each with its text and with what its review writes of it."""
        for n in range(CALLS_READ):
            read = await self.write(item("observe", kind="learning:call_result", quote="linea uno de prueba",
                                         fields=CALL_READ), file_id=f"toy-intake-call-{n}", file_text=SAID)
            assert not read.failed, read.text

    async def samples(self, day=DAY):
        inp = await ProgrammeReader(self.store, self.registry, {}).read(USER, SLUG, "learning", day, day)
        items = progress("intake", LEARNING, inp.facts, inp.epoch, inp.evidence, None)
        return {i.name.rsplit(":", 1)[-1]: i.state.value for i in items if i.name.startswith("learning:sample:")}


@pytest.fixture
async def course(kit_db):
    c = Course(kit_db())
    await c.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=MORNING,
                                                        start_on=DAY))
    opened = await c.write(item("set", attribute="bound_for", value="intake"), step="learning:level_change")   # no start lived
    assert not opened.failed, opened.text
    return c


def _sample(skill, **fields):
    return item("observe", kind="learning:sample", fields={"skill": skill, "help": "alone"}, **fields)


async def test_typed_words_are_a_sample_of_writing_and_reading_and_never_of_speaking(course):
    answer = await course.write(_sample("writing"), _sample("reading"), _sample("speaking"))
    assert answer.refused == 1
    assert "learning:sample with skill speaking is not taken from a turn source; it takes file_quote" in answer.text
    spoken = await course.write(*(_sample(skill) for skill in SKILLS), modality=Modality.SPOKEN)
    assert spoken.refused == 4 and spoken.text.count("is not taken from spoken words; it takes typed") == 4
    assert await course.samples() == {"reading": "done", "speaking": "open", "writing": "done"}


@pytest.mark.parametrize("fields, told, untold", [
    ({"skill": "speaking"}, "with skill speaking is not taken from a turn source; it takes file_quote", "turn_quote"),
    ({"skill": "writing"}, "with skill writing is not taken from a turn source; it takes turn_quote; send it with a quote", "file_quote"),
    ({"skill": "drawing"}, "it takes turn_quote, file_quote; send it with a quote", "with skill drawing"),
    ({}, "learning:error names its skill", "with skill")])
async def test_a_mistake_without_its_quote_is_told_the_source_of_its_own_skill(course, fields, told, untold):
    answer = await course.write(item("observe", kind="learning:error", fields={"item": "G01", **fields}))
    assert answer.failed and told in answer.text and untold not in answer.text, answer.text


async def test_the_intake_concludes_with_speaking_not_shown_and_a_call_gives_the_sample_later(course):
    await course.typed_tasks()
    for skill in ("listening", "reading", "writing"):
        placed = await course.write(item("set", attribute="learning:level", key=skill, fields={"value": "A1"}))
        assert not placed.failed, placed.text
    await course.write(item("set", attribute="learning:first_language", fields={"value": "other"}), *TOLD)
    early = await course.write(item("set", attribute="bound_for", value="goals", why="Correction: intake is done"))
    assert early.failed and "learning:level:speaking" in early.text
    end = (item("set", attribute="learning:level", key="speaking", standing="not_shown", why="Correction: no call came"),
           item("set", attribute="bound_for", value="goals", why="Correction: intake is done"))
    hasty = await course.write(*end)                                                    # the evening of the tasks
    assert hasty.refused == 1 and "not on record: calls with Lelik that were read, 0 of 3. They" in hasty.text
    next_day = MORNING + timedelta(days=1)
    said = await course.write(*end, now=next_day)
    assert not said.failed and said.refused == 0, said.text
    call = await course.write(_sample("speaking", quote="linea uno de prueba"),
                              _sample("writing", quote="linea dos de prueba"), file_id="toy-call-1", file_text=SAID, now=next_day)
    assert call.refused == 1 and "with skill writing is not taken from a file_quote source; it takes turn" in call.text
    assert (await course.samples(DAY + timedelta(days=1)))["speaking"] == "done"


async def test_a_label_and_a_sample_are_taken_as_the_tool_invites_them(course):
    held = await course.write(
        item("set", attribute="learning:item_label", key="G01:writing", value="known_paper"),
        item("set", attribute="learning:item_label", key="G02:writing", value="shaky", fields={"next_check": "2027-03-10"}),
        _sample("writing", quote="Texto de prueba"),
        item("observe", kind="learning:can_do_attempt", quote="Texto de prueba",
             fields={"can_do": "CD028", "skill": "writing", "help": "alone"}))
    assert not held.failed and held.text.count("the quote is left out") == 2, held.text
    read = await course.store.read_projection(USER, SLUG, ("learning:item_label",),
                                              keys={"learning:item_label": ("G01:writing", "G02:writing")})
    fields = {name.key: dict(doc.value(name.key).fields) for name, doc in read.docs.items()}
    assert fields["G01:writing"] == {"value": "known_paper"}
    assert fields["G02:writing"] == {"value": "shaky", "next_check": date(2027, 3, 10)}
    stored = (await course.store.evidence_since(USER, SLUG, DAY)).records
    assert {(e.evidence_kind, e.source.kind, e.answer_text) for e in stored} == {
        ("learning:sample", "turn", TYPED), ("learning:can_do_attempt", "turn", TYPED)}


async def test_an_intake_that_labelled_nothing_says_so_until_the_first_label_and_does_not_wait_for_it(course):
    async def shown():
        read = await ProgrammeReader(course.store, course.registry, {}).read(USER, SLUG, "learning", DAY, DAY)
        return render_summary(read, RunKind.CHAT)

    first = await shown()
    assert "- learning:item_label: none yet" in first.text and first.cut == ()
    for skill in SKILLS:
        await course.write(item("set", attribute="learning:level", key=skill, fields={"value": "A1"}))
    await course.write(item("set", attribute="learning:first_language", fields={"value": "other"}))
    placed = (await shown()).text
    assert "every placed belief has a value or not_shown: yes" in placed and "learning:item_label: none yet" in placed
    await course.write(item("set", attribute="learning:item_label", key="G01:writing", value="shaky"))
    assert "item_label" not in (await shown()).text


async def test_the_labels_are_looked_for_while_the_intake_is_at_work_and_one_is_enough(course, monkeypatch):
    asked = []
    by_key = course.store.values_by_key

    async def counted(user_id, slug, attribute, limit):
        asked.append((attribute, limit))
        return await by_key(user_id, slug, attribute, limit)

    monkeypatch.setattr(course.store, "values_by_key", counted)
    reader = ProgrammeReader(course.store, course.registry, {})
    await reader.read(USER, SLUG, "learning", DAY, DAY)
    assert asked == [("learning:item_label", 1)]
    await course.typed_tasks()
    await course.calls_read()
    goals = await course.write(*PLACED, *TOLD, item("set", attribute="bound_for", value="goals"))
    assert not goals.failed, goals.text
    asked.clear()
    read = await reader.read(USER, SLUG, "learning", DAY, DAY)
    assert asked == [] and read.empty == ()


async def test_a_name_without_its_package_is_told_as_it_is_stored(course):
    answer = await course.write(item("set", attribute="item_label", key="G01:writing", value="shaky"))
    assert answer.failed and "no attribute 'item_label'; name it as it is stored: learning:item_label" in answer.text


@pytest.mark.parametrize("language", [{"value": "other", "name": "Toylang"}, {"value": "es"}])
async def test_an_attempt_at_a_can_do_is_taken_in_a_course_with_a_pack_and_without_one(course, language):
    def tried(skill, help_="not_done", **more):
        return item("observe", kind="learning:can_do_attempt", fields={"can_do": "toy-own-name", "skill": skill, "help": help_}, **more)

    await course.write(item("set", attribute="learning:language", fields=language), step="start")
    typed = await course.write(tried("reading"), tried("writing", "alone"))
    call = await course.write(tried("speaking", quote="linea uno de prueba"), file_id="toy-call-1", file_text=SAID)
    assert not typed.failed and not call.failed, typed.text + call.text
    held = (await course.store.evidence_since(USER, SLUG, DAY, ("learning:can_do_attempt",))).records
    assert [e.fields["skill"] for e in held] == ["reading", "writing", "speaking"]
