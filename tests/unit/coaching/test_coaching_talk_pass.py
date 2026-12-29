"""The finished sittings of a folded talk gone over once more by a pass of the fold (`services/coaching/talk_pass.py`), over
`talk_world.py`: what is read and what of it can carry a quote, what is written, that a turn is read once, and what a failure
costs. How a pass is asked, stored and survived is the runner's (`test_project_fold_passes.py`). Every value is invented."""
import logging
from datetime import timedelta

import pytest

from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.talk_world import DAY, TalkWorld

BOTH = {"1 of 2": {"drills": [(2, "left")]}, "2 of 2": {"drills": [(3, "right")]}}


@pytest.fixture
async def world(kit_db):
    """Four messages; the practice is held from the second to the third."""
    made = TalkWorld(kit_db)
    await made.programme()
    await made.say("Toy one.", "Toy two.", "Toy three.", "Toy four.")
    await made.practice(2, 3)
    made.model.script = dict(BOTH)
    return made


async def test_the_talk_is_read_written_and_labelled_before_the_cut(world):
    assert await world.goes_over() == [1, 2, 3, 4] and (await world.session()).generation == 0
    assert world.drills() == [(2, "left"), (3, "right")] and world.half.labelled == [2]     # labels see what was just stored
    talk, reading = world.half.asked[0]
    assert [t.number for t in talk.turns] == [1, 2, 3, 4] and reading.numbers == {2, 3}
    assert [s.box for s in reading.sittings] == [toy.SESSION]
    assert {e["turn"]["generation"] for e in world.kit.raw("coaching_evidence").values()} == {0}
    await world.fold()
    assert world.turns() == [] and len(world.model.calls) == 2 and world.half.labelled == [2, 2]


async def test_a_talk_with_no_sitting_of_the_types_asks_nothing(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, 2, box=toy.CHECKIN)
    await world.fold()
    assert world.model.calls == [] and world.half.asked == []


async def test_a_project_of_no_coaching_type_and_a_type_that_reads_no_talk_ask_nothing(world):
    project = await world.projects.get_project(USER, SLUG)
    await world.goes_over()
    asked = len(world.half.asked)
    assert await world.talk_pass.requests(USER, project.model_copy(update={"template": "goal"}), world.moment) == ()
    world.talk_pass._folds = {toy.PACKAGE: object()}
    assert await world.talk_pass.requests(USER, project, world.moment) == () and len(world.half.asked) == asked


async def test_an_item_on_a_turn_outside_the_sitting_is_dropped(world, caplog):
    caplog.set_level(logging.INFO)
    world.model.script = {"1 of 2": {"drills": [(1, "left"), (2, "left"), (4, "right")]}}
    await world.fold()
    assert world.drills() == [(2, "left")] and "2 item(s) rest on no turn read now" in caplog.text


# ----------------------------------------------------------------------------- a turn is read once


async def test_a_turn_the_session_keeps_is_read_at_the_first_fold_and_never_again(world):
    await world.fold(keep=[3, 4])
    assert world.turns() == [3, 4] and world.half.asked[0][1].numbers == {2, 3}
    await world.fold()
    assert world.turns() == [] and len(world.model.calls) == 2


async def test_a_kept_turn_stands_beside_the_next_reading_and_can_carry_no_quote_there(world):
    await world.fold(keep=[3, 4])
    [five] = await world.say("Toy five.", minute=20)
    await world.practice(five, five, seq=2)
    world.model.script = {"1 of 2": {"drills": [(3, "left"), (five, "left")]}}
    await world.fold()
    talk, reading = world.half.asked[-1]
    assert reading.numbers == {five} and {3, 4} <= {t.number for t in talk.turns}
    assert world.drills() == [(2, "left"), (3, "right"), (five, "left")] and world.turns() == []


async def test_a_sitting_cut_in_two_by_a_fold_is_read_in_both_parts(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, None)
    world.model.script = {"1 of 2": {"drills": [(1, "left")]}}
    await world.fold()
    await world.say("Toy three.", "Toy four.", minute=30)
    await world.practice(1, 3)
    world.model.script = {"1 of 2": {"drills": [(3, "left"), (4, "left")]}}
    await world.fold()
    assert set().union(*(reading.numbers for _, reading in world.half.asked)) == {1, 2, 3}
    assert world.drills() == [(1, "left"), (3, "left")]


async def test_the_middle_of_a_meeting_two_folds_cut_is_read_though_the_meeting_is_over_by_then(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, None)
    await world.fold()
    await world.say("Toy three.", "Toy four.", minute=30)
    await world.practice(1, 5, messages=5)          # its fifth message is of the next session: it came while this one is folded
    await world.fold()
    assert {frozenset(r.numbers) for _, r in world.half.asked} == {frozenset({1, 2}), frozenset({3, 4})}


@pytest.mark.parametrize("messages", [None, 2])
async def test_the_chat_after_a_meeting_is_not_the_meetings(kit_db, messages):
    """A meeting at noon, folded and read; then chat, then a meeting in the evening: the archive brings the noon back without ids."""
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, 2, messages=messages)
    await world.fold()
    await world.say("Toy chat.", "Toy evening.", minute=60)
    await world.practice(4, 4, seq=2)
    await world.fold()
    talk, reading = world.half.asked[-1]
    assert reading.numbers == {4} and [s.seq for s in reading.sittings] == [2] and [t.number for t in talk.turns] == [1, 2, 3, 4]


# ----------------------------------------------------------------------------- what fails


async def test_one_request_without_an_answer_leaves_what_the_other_found(world):
    world.model.script = {**BOTH, "2 of 2": RuntimeError("toy model down")}
    await world.fold()
    assert world.drills() == [(2, "left")] and world.half.labelled == [1] and world.turns() == []


async def test_an_answer_with_no_shape_of_one_is_none(world):
    world.model.script = {**BOTH, "2 of 2": {"drills": "toy"}}
    await world.fold()
    assert world.drills() == [(2, "left")]


async def test_both_requests_are_under_way_together(world):
    await world.fold()
    assert world.model.most == 2


async def test_what_a_delivery_that_died_stored_is_answered_as_on_record_by_the_next(world, monkeypatch):
    _fails_at(monkeypatch, world.store, "read_root", 4)                 # the pass's, twice, then the items' writer's, then the values'
    await world.goes_over()
    assert world.drills() == [(2, "left"), (3, "right")] and world.half.labelled == []
    await world.fold()
    assert world.drills() == [(2, "left"), (3, "right")] and set(world.half.labelled) == {2} and len(world.model.calls) == 2


def _fails_at(monkeypatch, thing, name, call):
    """`thing.name` raises at its `call`-th call from now on, and at no other."""
    right, seen = getattr(thing, name), []

    async def falls(*args, **kwargs):
        seen.append(name)
        if len(seen) == call:
            raise RuntimeError("toy store down")
        return await right(*args, **kwargs)
    monkeypatch.setattr(thing, name, falls)


@pytest.mark.parametrize("call, stored", [(1, [(3, "right")]), (2, [(2, "left")])])
async def test_an_item_a_failing_store_did_not_take_costs_itself_alone_and_is_an_error_of_the_log(world, monkeypatch, caplog, call, stored):
    _fails_at(monkeypatch, world.store, "commit", call)
    await world.fold()
    assert world.drills() == stored and world.half.labelled == [1] and world.turns() == []
    assert any(r.levelno == logging.ERROR and "1 item(s) not written: something failed" in r.getMessage() for r in caplog.records)


async def test_an_item_a_rule_refuses_is_an_end(world, caplog):
    world.model.script = {**BOTH, "2 of 2": {"drills": [(3, "no such side")]}}
    await world.fold()
    assert world.drills() == [(2, "left")] and not any("something failed" in r.getMessage() for r in caplog.records)


# ----------------------------------------------------------------------------- the earlier words of the day


async def _noon_then_evening(kit_db, days=0):
    """A talk of three messages folded and gone, then a practice of one message, the same day or `days` later."""
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy noon one.", "Toy noon two.", "Toy noon three.", answer="Toy told.")
    await world.fold()
    assert world.model.calls == []
    world.clock.now += timedelta(days=days, hours=6)
    [four] = await world.say("Toy evening.")
    await world.practice(four, four, on=DAY + timedelta(days=days))
    return world


async def test_the_days_earlier_words_come_back_from_the_archive_and_can_carry_no_quote(kit_db):
    world = await _noon_then_evening(kit_db)
    world.model.script = {"1 of 2": {"drills": [(2, "left"), (4, "left")]}}
    await world.fold()
    [(talk, reading)] = world.half.asked
    evening = talk.turns[-1]
    assert [(t.number, t.id, t.typed, t.words, t.answer) for t in talk.before(evening)] == [
        (1, "", False, "Toy noon one.", "Toy told."), (2, "", False, "Toy noon two.", "Toy told."),
        (3, "", False, "Toy noon three.", "Toy told.")]
    assert talk.sees_day_before(evening) and reading.numbers == {4} and world.drills() == [(4, "left")]


async def test_an_archive_that_is_not_there_leaves_the_day_as_one_whose_beginning_nobody_saw(kit_db):
    world = await _noon_then_evening(kit_db)
    world.files.clear()
    await world.fold()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [4] and not talk.sees_day_before(talk.turns[-1])


async def test_words_of_a_day_before_are_not_brought_and_tell_that_the_day_is_whole(kit_db):
    world = await _noon_then_evening(kit_db, days=1)
    await world.fold()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [4] and talk.sees_day_before(talk.turns[-1])
    assert talk.since_day == DAY


async def test_a_fold_of_a_month_before_that_kept_no_turn_tells_that_the_day_is_whole(kit_db):
    world = await _noon_then_evening(kit_db, days=70)
    await world.fold()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [4] and talk.sees_day_before(talk.turns[-1])


async def test_on_a_day_of_two_folds_the_one_before_them_is_found_in_the_month_before(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy long ago.")
    await world.fold()
    world.clock.now += timedelta(days=20)
    while world.clock.now.day != 9:                 # well into another month
        world.clock.now += timedelta(days=1)
    await world.say("Toy noon.")
    await world.fold()
    world.clock.now += timedelta(hours=3)
    [three] = await world.say("Toy evening.")
    await world.practice(three, three, on=world.clock.now.date())
    await world.fold()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [2, 3] and talk.sees_day_before(talk.turns[-1])
