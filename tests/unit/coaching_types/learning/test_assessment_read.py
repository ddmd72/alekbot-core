"""An assessment meeting's words read as bricks, over the course's own records (COACHING_PLATFORM_RFC §5.7): the quotes and the labels go
through the kernel's writer and Learning's half as composition builds it, and what the tutor is shown of the assessment stays as
it was. The reader's answers are a script. Every value is a marker."""
from datetime import timedelta

import pytest

from src.composition.coaching_setup import (ServicesDeps, TypeEntry, _course_things, _shelf, coaching_folds, learning_fold,
                                            learning_services)
from src.domain.coaching.extension.services import ProgrammeRef
from src.domain.coaching_hooks import FoldMoment, FoldTurn
from src.domain.coaching_types.learning.assessment import ASSESSMENT
from src.domain.coaching_types.learning.brick_label import brick_labels
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.talk_answer import brick_writes, read_answer
from src.domain.coaching_types.learning.talk_list import brick_calls
from src.services.coaching.fold_writes import FoldWriter, read_talk
from src.services.coaching.programme_reader import ProgrammeReader
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_acquaintance import WEEK
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY

NO_LABEL = "- learning:item_label: none yet\n"            # the one condition of the intake's end the labels meet
TALK = (("Línea uno de prueba. Línea dos de prueba.", "Vale. Otra cosa ahora."), ("Línea tres mala. Caja roja.", "Vale."))


def _entry(id_, mark, covers, *quotes, missing=""):
    return {"id": id_, "mark": mark, "covers": covers, "missing": missing, "quotes": [
        {"m": m, "text": text, "shows": shows, "copied": False} for m, text, shows in quotes]}


ANSWER = {"bricks": [
    _entry("G01", "right", "whole", (1, "Línea uno de prueba.", "right"), (1, "Línea dos de prueba.", "right")),
    _entry("G02", "right", "part", (2, "Caja roja.", "right"), missing="toy corner"),
    _entry("G03", "wrong", "part", (2, "Línea tres mala.", "wrong"), missing="toy"),
    _entry("G04", "right", "part", (2, "never written", "right"), missing="toy"), _entry("TOY9", "right", "whole", (1, "Línea uno", "right"))]}


class Meeting(LessonWorld):
    """An intake whose meeting was held and closed, its talk read some hours later."""

    async def held(self):
        await self.begin((), bound_for="intake")
        turn = await self.turn()
        await self.wrote(turn.coaching("start", *WEEK))
        await self.wrote(turn.lesson("open", line="trial"))
        await self.tried("writing", 1)                              # the tutor marks a can-do itself, in every meeting
        start = self.clock.now
        self.told = tuple(FoldTurn(n, f"talk-{n}", start + timedelta(minutes=n), True, words, answer)
                          for n, (words, answer) in enumerate(TALK, start=1))
        self.clock.now += timedelta(hours=1)
        await self.wrote((await self.turn()).lesson("close", ran="yes"))
        self.clock.now += timedelta(hours=2)
        return self

    async def talk(self):
        read = await self.reader.read(USER, SLUG, "learning", self.today(), (await self.store.read_root(USER, SLUG)).start_on, state=True)
        return await read_talk(self.store, ProgrammeRef(USER, SLUG), read.facts, self.moment, 4)

    @property
    def moment(self):
        return FoldMoment(self.clock.now, None, ZONE, self.told)

    async def read(self, answer=ANSWER):
        """What the reading of the meeting does, but for its calls: the list, the quotes, the labels."""
        deps = ServicesDeps(self.host.projects, self.host.store, self.host.guard, records=self.store)
        self.reader = ProgrammeReader(self.store, REGISTRY, {"learning": learning_services(deps)})
        folds = coaching_folds(REGISTRY, deps, (TypeEntry("learning", descriptor, learning_services, fold=learning_fold),))
        writer = FoldWriter(self.store, REGISTRY, self.reader.read, self.kernel.write, folds)
        project, things, shelf = await self.host.projects.get_project(USER, SLUG), _course_things(LEARNING), _shelf(self.store)
        programme, numbers = ProgrammeRef(USER, SLUG), {t.number for t in self.told}
        calls = brick_calls(await self.talk(), things, await shelf(programme), numbers)
        said = read_answer(answer, [i for call in calls for i in call.ids])
        quotes = await writer.write(USER, project, self.moment, brick_writes(said))
        labels = await writer.write(USER, project, self.moment, brick_labels(
            await self.talk(), things, await shelf(programme), said.bricks, numbers))
        return calls, quotes, labels

    def stored(self):
        return {name: self.kit.raw(name) for name in ("coaching_evidence", "coaching_log", "coaching_current")}


@pytest.fixture
async def meeting(kit_db):
    return await Meeting(kit_db).held()


async def test_the_quotes_and_the_labels_that_follow_are_stored_once(meeting):
    calls, quotes, labels = await meeting.read()
    assert (quotes.written, quotes.refused) == (4, 1) and (labels.written, labels.refused) == (3, 0)
    found = [(e["fields"]["item"], e["fields"]["verdict"], e["answer_text"]) for e in meeting.evidence()
             if e["evidence_kind"] == "learning:verdict"]
    assert found == [("G01", "right", "Línea uno de prueba."), ("G01", "right", "Línea dos de prueba."), ("G02", "right", "Caja roja."),
                     ("G03", "wrong", "Línea tres mala.")]
    shelf = await _shelf(meeting.store)(ProgrammeRef(USER, SLUG))
    held = {key: dict(shelf.label(key).fields) for key in ("G01:writing", "G02:writing", "G03:writing")}
    assert held == {"G01:writing": {"value": "known_paper"}, "G03:writing": {"value": "unknown"},
                    "G02:writing": {"value": "in_part", "check": "not seen yet: toy corner"}}
    assert len(shelf.labels) == 3 and all(shelf.label(key).cites for key in held)

    before = meeting.stored()
    again, quotes, labels = await meeting.read()
    assert (quotes.written, labels.written) == (0, 0) and meeting.stored() == before
    assert "G01" in calls[0].ids and "G01" not in [i for call in again for i in call.ids]


@pytest.mark.parametrize("days, is_open", [(0, False), (3, False), (3, True)])
async def test_the_summary_and_the_cards_of_an_assessment_say_the_same_but_for_the_one_condition(meeting, days, is_open):
    if days:
        meeting.night(days)
    if is_open:
        await meeting.wrote((await meeting.turn()).lesson("open", line="trial"))
    before = await meeting.turn()
    _, quotes, labels = await meeting.read()
    assert quotes.written and labels.written
    after = await meeting.turn(again=True)
    assert "step at work: `intake`" in before.note and before.note.count(NO_LABEL) == 1
    assert before.note.replace(NO_LABEL, "") == after.note
    assert before.start.cards == after.start.cards and before.start.mode == after.start.mode == ASSESSMENT
