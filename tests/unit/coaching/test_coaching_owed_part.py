"""A sitting with a part held elsewhere, later (`LineRule.owes`, COACHING_PLATFORM_RFC §5.5.5), on the toy type: when its
line is done, what the record says until then, an addition to one named sitting (`SittingInterface.amend`), and the fields a
record keeps that say nothing of the client (`Box.by_code`). Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.coaching.api import FieldKind, FieldSpec, owes, with_line_rule
from src.domain.coaching.names import TRIAL_LINE
from src.domain.coaching.pages import sittings_page
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.strands import last_sittings
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.services.coaching.sitting_service import SittingService
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER
from tests.unit.coaching.test_coaching_line_rule import CUT, LEFT, RIGHT, YES, _at, _close, _facts
from tests.unit.coaching.test_coaching_sitting_service import BOX, CoverWorld
from tests.unit.coaching.write_world import DAY, item

ASSETS = TypeAssets(toy.SKILLS, toy.TEXTS)
OWED, IN = {"walk": "owed"}, {"walk": "in"}
WALK, ROUTE = FieldSpec("walk", FieldKind.ENUM, ("owed", "in")), FieldSpec("route")
OWING = with_line_rule(
    replace(toy.BOXES[0], named=toy.NAMED, evidence_kinds=toy.COVER_BOX.evidence_kinds, by_code=("walk", "route"),
            record_fields=(*toy.BOXES[0].record_fields, WALK, ROUTE)),
    replace(toy.COVER_RULE, owes=("walk", "owed")))
OWING_TYPE = replace(toy.cover_descriptor(), boxes=(OWING, toy.BOXES[1]))
REGISTRY = CoachingRegistry.build([TypeRegistration(OWING_TYPE, assets=ASSETS)])


def _held(record, *evidence, **args):
    return _close(replace(_at(), record=record), *evidence, box=OWING, **args).record


# ----------------------------------------------------------------------------- what a close decides


@pytest.mark.parametrize("record, evidence, report, outcome, flags", [
    (OWED, (LEFT, RIGHT), YES, "partial", ()),                              # all answered: only the walk is missing
    (IN, (LEFT, RIGHT), YES, "done", ()),
    ({}, (LEFT, RIGHT), YES, "done", ()),                                   # a record of before there was a walk
    (OWED, (LEFT,), YES, "partial", ("yes_kept_partial",)),                 # an answer is missing too, and that is flagged
    (IN, (LEFT,), YES, "partial", ("yes_kept_partial",)),
    (IN, (LEFT, RIGHT), CUT, "partial", ()),
    (OWED, (LEFT, RIGHT), {**YES, **IN}, "done", ()),                       # it came with the close itself
])
def test_a_line_is_done_once_its_sitting_owes_nothing_more(record, evidence, report, outcome, flags):
    held = _held(record, *evidence, report=report)
    assert (held.outcome.value, held.envelope.flags) == (outcome, flags)
    assert owes(OWING, held.record) == (held.record.get("walk") == "owed")


def test_a_line_that_only_owes_its_part_did_not_end_short():
    held = _held(OWED, LEFT, RIGHT, report={**YES, "stopped": "stuck", "stopped_words": "toy reason"})
    assert held.outcome.value == "partial" and "stopped" not in held.record and "stopped_words" not in held.record


@pytest.mark.parametrize("record", [OWED, IN, {**OWED, "route": "past the toy mill"}])
def test_what_code_keeps_is_no_sign_that_a_sitting_was_held(record):
    assert _held(record, closer="day_end").outcome.value == "unknown"
    assert _held({**record, "felt": "steady"}, closer="day_end").outcome.value == "partial"


def test_the_summary_leaves_codes_fields_to_the_type_and_the_page_shows_the_one_still_owed():
    held = _held({**OWED, "route": "past the toy mill"}, LEFT, RIGHT, report=YES)
    [strand] = last_sittings(OWING_TYPE, _facts(held), False)
    page = sittings_page(f"{DAY:%Y-%m}", [held], OWING_TYPE)
    assert "toy mill" not in page and "walk: owed" in page
    assert not any("toy mill" in line or "walk" in line for line in strand.lines)
    came = replace(held, record={**held.record, **IN})
    assert "walk" not in sittings_page(f"{DAY:%Y-%m}", [came], OWING_TYPE)


# ----------------------------------------------------------------------------- the interface


class OwingWorld(CoverWorld):
    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)

        async def nothing(user_id, slug, package) -> None:
            return None

        self.store = FirestoreCoachingStore(self.kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([OWING_TYPE]))
        self.writes = CoachingWriteService(self.store, REGISTRY, self.dispatch.dispatch, clock=self.clock)
        self.sittings = SittingService(self.store, REGISTRY, nothing, clock=self.clock)

    async def evening(self, *sides, days=0, line=None, fields=YES, seq=1):
        turn = f"t-{days}-{seq}"
        assert (await self.open(days=days, line=line, turn=turn)).opened
        for side in sides:
            await self.side(side, days=days, turn=turn)
        return (await self.close(fields, days=days, turn=turn)).record

    async def walked(self, held, days, fields=IN, turn="t-walk"):
        return await self.sittings.amend(self.run(turn=turn, days=days), BOX, held.envelope.id, fields, "the walk came in")


@pytest.fixture
async def world(kit_db):
    made = OwingWorld(kit_db)
    outline = [{"drill": "stand"}, {"drill": "hop"}]
    answer = await made.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True),
                              run=made.run(turn="t-plan"))
    assert not answer.failed, answer.text
    return made


async def test_every_new_sitting_of_a_line_owes_it_from_its_first_write_and_the_trial_does_not(world):
    opened = await world.sittings.open(world.run(turn="t-open"), BOX, "chat", world.line(), DAY,
                                       record={"route": "past the toy mill"})
    assert world.stored()[opened.record.envelope.id]["record"] == {**OWED, "route": "past the toy mill"}
    again = await world.sittings.open(world.run(turn="t-2"), BOX, "chat", world.line(), DAY, record={"route": "another"})
    assert not again.opened and again.record.record["route"] == "past the toy mill"         # one that is open is fed
    await world.close()
    told = await world.report(1, {"ran": "cut_short"}, days=0, line=world.line())
    assert told.opened and told.record.record["walk"] == "owed"
    assert (await world.open(days=1, line=TRIAL_LINE)).record.record == {}


async def test_an_opening_with_a_field_the_box_does_not_have_writes_nothing(world):
    refused = await world.sittings.open(world.run(turn="t-open"), BOX, "chat", world.line(), DAY, record={"gone": "x"})
    assert isinstance(refused, str) and "gone" in refused and not world.stored()


async def test_the_line_is_done_the_day_its_missing_part_comes_and_the_pointer_goes_on_from_it(world):
    held = await world.evening("left", "right")
    assert held.outcome.value == "partial" and world.next_line() == "u1:l1"
    done = await world.walked(held, days=3)
    assert (done.record.outcome.value, done.record.record["walk"], world.next_line()) == ("done", "in", "u1:l2")
    assert done.record.performed_on == DAY and done.record.closed_by == "toy:close"
    again = await world.walked(held, days=4, turn="t-again")
    assert again.record.outcome.value == "done" and world.next_line() == "u1:l2"


async def test_what_was_shown_in_the_late_part_answers_its_own_sitting(world):
    held = await world.evening("left")
    await world.side("right", days=2, turn="t-walk")
    assert (await world.walked(held, days=2)).record.outcome.value == "done"


async def test_of_two_sittings_of_one_line_on_one_day_the_named_one_gets_it(world):
    first = await world.evening("left", "right")
    second = await world.evening("left", "right", seq=2)
    await world.walked(first, days=1)
    records = {key: held["record"]["walk"] for key, held in world.stored().items()}
    assert records == {first.envelope.id: "in", second.envelope.id: "owed"}


async def test_a_late_part_never_takes_the_pointer_back(world):
    held = await world.evening("left", "right", fields={**YES, "next_line": "u1:l2"})
    await world.evening("left", "right", days=1, line=world.line("u1:l2"), fields={**YES, **IN})
    assert world.next_line() is None
    assert (await world.walked(held, days=2)).record.outcome.value == "done" and world.next_line() is None


async def test_an_open_sitting_is_not_added_to_and_one_of_an_ended_day_is_closed_first(world):
    opened = (await world.open()).record
    await world.side("left")
    assert "an open sitting is fed" in await world.walked(opened, days=0)
    added = await world.walked(opened, days=1)
    assert (added.record.closed_by, added.record.record["walk"], added.record.outcome.value) == ("day_end", "in", "partial")


@pytest.mark.parametrize("key", [f"{DAY}:{BOX}:7", f"{DAY + timedelta(days=9)}:{BOX}:1", "no key", ""])
async def test_a_sitting_that_is_not_there_is_never_made_up(world, key):
    answer = await world.sittings.amend(world.run(turn="t-x"), BOX, key, IN, "toy reason")
    assert isinstance(answer, str) and "has no sitting" in answer and not world.stored()
    assert not (await world.store.open_sittings(USER, SLUG)).records


# ----------------------------------------------------------------------------- what startup refuses


@pytest.mark.parametrize("box, problem", [
    (with_line_rule(replace(toy.BOXES[0], named=toy.NAMED), replace(toy.COVER_RULE, owes=("walk", "owed"))),
     "'walk' is no field of its record that takes 'owed'"),
    (replace(OWING, by_code=("route",)), "'walk', which it owes, is not declared as written by code"),
    (replace(OWING, by_code=("walk", "gone")), "by code: 'gone' is no field of its record"),
])
def test_startup_refuses_a_part_that_no_record_could_hold(box, problem):
    assert any(problem in p for p in descriptor_problems(replace(OWING_TYPE, boxes=(box, toy.BOXES[1])), ASSETS))


def test_the_toy_that_owes_a_part_validates_clean():
    assert descriptor_problems(OWING_TYPE, ASSETS) == ()
