"""The evidence a step does not end without (`src/domain/coaching/held_evidence.py`, `ChecklistItem.held`): how an item
stands, what a type may declare, and that a type which declares none is held by nothing new. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.anchors import Anchor
from src.domain.coaching.extension.steps import ChecklistItem, ChecklistKind, Held, StepUse
from src.domain.coaching.held_evidence import HeldRead, held_stands
from src.domain.coaching.records import EvidenceRecord, EvidenceSource
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching.write_rules import held_at_end
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import value

ASSETS = TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)
CLEAN = toy.descriptor()
HELD = ChecklistItem(ChecklistKind.EVIDENCE, "toy:drill", count=2, words="drills", held=Held("toy:level"))
BEGAN = value("val-1", "bound_for", {"value": "intake"}).envelope
START = Anchor(BEGAN.id, BEGAN.on, BEGAN.at)


def _with(item, step="intake"):
    use = CLEAN.steps.use(step) or StepUse(step, "common")
    uses = tuple(u for u in CLEAN.steps.uses if u.step != step) + (replace(use, checklist=(*use.checklist, item)),)
    return replace(CLEAN, steps=replace(CLEAN.steps, uses=uses))


def _moved(record, days, **more):
    env = record.envelope
    return replace(record, envelope=replace(env, on=BEGAN.on + timedelta(days=days),
                                            at=BEGAN.at + timedelta(days=days, **more)))


def _drill(n, days):
    record = EvidenceRecord(replace(BEGAN, id=f"ev-{n}"), "toy:drill", {}, EvidenceSource("turn", modality="typed"))
    return _moved(record, days, minutes=n)


def _level(days, standing=None, vid="val-9", supersedes=None):
    record = _moved(value(vid, "toy:level", {"grade": 2} if standing is None else {}), days, hours=1)
    return replace(record, standing=standing or "provisional", supersedes=supersedes)


@pytest.mark.parametrize("drills, said, have, met", [
    ((), (), 0, False),
    ((0, 0), (), 2, True),                                              # the count, the same evening
    ((0,), (_level(0),), 1, False),                                     # a belief of the evening of the last one
    ((0,), (_level(1),), 1, True),
    ((0,), (_level(1, "not_shown"),), 1, True),
    ((), (_level(1),), 0, False),                                       # a value that rests on nothing
    ((), (_level(0, "not_shown"),), 0, False),                          # the day it began
    ((), (_level(1, "not_shown"),), 0, True),
    ((2,), (_level(1, "not_shown"),), 1, False),                        # an older no: something came after it
    ((), (_level(1, "not_shown", "val-8"), _level(1, None, "val-9", "val-8")), 0, False),      # a no taken back
])
def test_an_item_is_met_by_its_count_or_closed_by_its_belief_on_a_later_day(drills, said, have, met):
    read = HeldRead(START, tuple(_drill(n, days) for n, days in enumerate(drills, 1)), said)
    [stand] = held_stands((HELD,), _with(HELD), read)
    assert (stand.have, stand.met) == (have, met) and stand.words.startswith(f"drills, {have} of 2")


def test_nothing_counts_before_an_intake_began_nor_what_came_before_it():
    early = _drill(-1, 0)
    assert held_stands((HELD,), _with(HELD), HeldRead(START, (early,)))[0].have == 0
    assert not held_stands((HELD,), _with(HELD), HeldRead(None, (_drill(1, 0), _drill(2, 0))))[0].met


def test_a_type_that_holds_no_evidence_is_held_by_nothing_new():
    items = held_at_end(CLEAN, "intake")
    assert [i.name for i in items] == ["toy:level"] and held_stands(items, CLEAN, HeldRead(START)) == ()
    assert HELD in held_at_end(_with(HELD), "intake")


@pytest.mark.parametrize("item, step, said", [
    (replace(HELD, held=Held("toy:gone")), "intake", "no belief the intake places"),
    (replace(HELD, held=Held("rhythm")), "intake", "no belief the intake places"),
    (replace(HELD, words=""), "intake", "has no words for what it is"),
    (HELD, "goals", "only the intake holds evidence"),
])
def test_a_held_item_no_belief_could_close_is_refused_at_startup(item, step, said):
    assert descriptor_problems(_with(HELD), ASSETS) == ()
    assert any(said in problem for problem in descriptor_problems(_with(item, step), ASSETS))
