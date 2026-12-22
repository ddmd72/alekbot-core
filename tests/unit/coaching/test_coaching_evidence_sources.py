"""Where a record of evidence may come from (`src/domain/coaching/evidence_sources.py`, COACHING_PLATFORM_RFC §5.5.2):
the rule's table row by row, the write tool and the checklist under the same rule, a checklist item's key, and what
startup refuses in a declaration. On the toy's swing (left: a recording alone; right: typed words or a recording;
both: whatever the kind takes) and its drill (turn or code, typed). Every value is invented."""
from dataclasses import replace

import pytest

from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.evidence_sources import counts, sources_for
from src.domain.coaching.extension.steps import ChecklistItem, ChecklistKind, StepUse
from src.domain.coaching.extension.vocabulary import EvidenceKind, FieldKind, FieldSpec, SourcesBy
from src.domain.coaching.facts import Facts
from src.domain.coaching.names import Modality
from src.domain.coaching.records import EvidenceSource
from src.domain.coaching.step_at_work import progress
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching.vocabulary_parse import parse_vocabulary
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, drill
from tests.unit.coaching.write_world import World, item

SWING = toy.VOCABULARY.evidence_kind("toy:swing")
DRILL = toy.VOCABULARY.evidence_kind("toy:drill")
CLEAN = toy.descriptor()


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


@pytest.mark.parametrize("kind, source, modality, fields, taken", [
    (SWING, "code", None, {"side": "right"}, False),                 # a source the kind does not list
    (SWING, "turn", "spoken", {"side": "right"}, False),             # a turn's words in a modality it does not list
    (SWING, "turn_quote", "spoken", {"side": "both"}, False),
    (SWING, "file_quote", None, {"side": "right"}, True),            # a file records no modality: not asked
    (DRILL, "code", None, {"side": "left"}, True),
    (toy.VOCABULARY.evidence_kind("toy:remark"), "turn_quote", "spoken", {}, True),      # no modalities: any
    (SWING, "turn", "typed", {"side": "left"}, False),               # a value with its own sources
    (SWING, "file_quote", None, {"side": "left"}, True),
    (SWING, "turn", "typed", {"side": "right"}, True),
    (SWING, "turn_quote", "typed", {"side": "right"}, False),
    (SWING, "turn_quote", "typed", {"side": "both"}, True),          # a value with none of its own: the kind's
    (SWING, "file_quote", None, {}, False),                          # the field left out: it cannot be told
])
def test_each_row_of_the_rule(kind, source, modality, fields, taken):
    assert counts(kind, source, modality, fields) is taken


def test_the_sources_a_value_narrows_to():
    assert sources_for(SWING, {"side": "left"}) == ("file_quote",) and sources_for(SWING, {}) == ()
    assert sources_for(SWING, {"side": "both"}) == SWING.sources and sources_for(DRILL, {}) == DRILL.sources


async def test_the_write_tool_refuses_what_the_fields_value_may_not_come_from_and_says_what_it_takes(world):
    refused = await world.write("sitting", item("observe", kind="toy:swing", fields={"side": "left", "reps": 3}),
                                item("observe", kind="toy:swing", fields={"reps": 3}),
                                item("observe", kind="toy:swing", fields={"side": "right"}, quote="came quickly"))
    assert refused.refused == 3 and world.raw("coaching_evidence") == {}
    assert "toy:swing with side left is not taken from a turn source; it takes file_quote" in refused.text
    assert "toy:swing names its side" in refused.text
    assert "toy:swing with side right is not taken from a turn_quote source; it takes turn, file_quote" in refused.text
    kept = await world.write("sitting", item("observe", kind="toy:swing", fields={"side": "right", "reps": 3}),
                             item("observe", kind="toy:swing", fields={"side": "both"}, quote="came quickly"))
    assert not kept.failed, kept.text
    spoken = await world.write("sitting", item("observe", kind="toy:swing", fields={"side": "right"}),
                               run=world.run("t-2", modality=Modality.SPOKEN))
    assert texts.modality_refused("toy:swing", "spoken", ("typed",)) in spoken.text


# ----------------------------------------------------------------------------- the checklist

def _swing(id_, side, kind="file_quote", modality=None, about=()):
    return replace(drill(id_, minute=int(id_[-1])), evidence_kind="toy:swing", fields={"side": side}, about=about,
                   source=EvidenceSource(kind=kind, modality=modality))


def _items(evidence, *wanted, page_by="side"):
    steps = replace(CLEAN.steps, uses=(StepUse("start", "common", checklist=wanted),))
    d = replace(CLEAN, steps=steps, views=replace(CLEAN.views, page_by=page_by))
    return [(i.name, i.state.value, i.detail) for i in progress("start", d, Facts(day=DAY), None, evidence, None)]


def _wanted(key, kind="toy:swing"):
    return ChecklistItem(ChecklistKind.EVIDENCE, kind, key, count=1)


def test_a_checklist_items_key_is_the_kinds_page_by_value_where_it_has_one():
    """An intake asks for a sample of each side: the side is in the record's fields, and nothing else names it."""
    evidence = (_swing("ev-1", "left"), _swing("ev-2", "right"), _swing("ev-3", "left"))
    assert _items(evidence, _wanted("left"), _wanted("right"), _wanted("both"), _wanted(None)) == [
        ("toy:swing:left", "done", "2 of 1"), ("toy:swing:right", "done", "1 of 1"), ("toy:swing:both", "open", ""),
        ("toy:swing", "done", "3 of 1")]


def test_a_key_of_a_kind_without_the_field_or_a_type_without_page_by_is_what_the_record_is_about():
    remark = replace(drill("ev-1"), evidence_kind="toy:remark", fields={"text": "x"}, about=("kit-1",),
                     source=EvidenceSource(kind="turn_quote", modality="typed"))
    assert _items((remark,), _wanted("kit-1", "toy:remark"), _wanted("kit-2", "toy:remark")) == [
        ("toy:remark:kit-1", "done", "1 of 1"), ("toy:remark:kit-2", "open", "")]
    about = (_swing("ev-1", "left", about=("kit-1",)),)
    assert _items(about, _wanted("kit-1"), _wanted("left"), page_by=None) == [
        ("toy:swing:kit-1", "done", "1 of 1"), ("toy:swing:left", "open", "")]


def test_a_stored_record_the_write_tool_would_refuse_is_no_progress():
    typed_left = _swing("ev-1", "left", kind="turn", modality="typed")
    spoken_right = _swing("ev-2", "right", kind="turn", modality="spoken")
    assert _items((typed_left, spoken_right), _wanted("left"), _wanted("right")) == [
        ("toy:swing:left", "open", ""), ("toy:swing:right", "open", "")]


# ----------------------------------------------------------------------------- the declaration

def test_the_declaration_is_read_from_the_types_data():
    assert SWING.sources_by == SourcesBy("side", (("left", ("file_quote",)), ("right", ("turn", "file_quote"))))
    assert DRILL.sources_by is None


@pytest.mark.parametrize("given, problem", [
    ({"left": ["turn"]}, "vocabulary.evidence_kinds[0].sources_by: missing 'field'"),
    ({"field": "side", "left": "turn"}, "vocabulary.evidence_kinds[0].sources_by.left: a list, got 'turn'"),
    (["side"], "vocabulary.evidence_kinds[0].sources_by: a mapping"),
])
def test_a_declaration_that_does_not_parse_names_where(given, problem):
    with pytest.raises(ValueError) as refused:
        parse_vocabulary({"evidence_kinds": [{"id": "toy:e", "fields": [], "sources": ["turn"], "sources_by": given}]})
    assert str(refused.value).startswith(problem)


def _with_kind(by):
    side, reps = FieldSpec("side", FieldKind.ENUM, ("left", "right")), FieldSpec("reps", FieldKind.NUMBER)
    kind = EvidenceKind("toy:hop", (side, reps), ("turn", "file_quote"), sources_by=by)
    return replace(CLEAN, vocabulary=replace(CLEAN.vocabulary, evidence_kinds=CLEAN.vocabulary.evidence_kinds + (kind,)))


@pytest.mark.parametrize("by, problem", [
    (SourcesBy("reps", (("left", ("turn",)),)), "sources_by: 'reps' is no enumerated field of the kind"),
    (SourcesBy("height", (("left", ("turn",)),)), "sources_by: 'height' is no enumerated field of the kind"),
    (SourcesBy("side", (("up", ("turn",)),)), "sources_by: side has no value 'up'"),
    (SourcesBy("side", (("left", ("code",)),)), "sources_by: 'left' takes one or more of the kind's sources"),
    (SourcesBy("side", (("left", ()),)), "sources_by: 'left' takes one or more of the kind's sources"),
])
def test_startup_refuses_a_rule_that_cannot_hold(by, problem):
    assets = TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)
    assert f"evidence kind toy:hop: {problem}" in descriptor_problems(_with_kind(by), assets)
    assert descriptor_problems(_with_kind(SourcesBy("side", (("left", ("turn",)),))), assets) == ()


def test_startup_refuses_a_checklist_key_no_record_can_have():
    uses = CLEAN.steps.uses + (StepUse("plan", "common", checklist=(_wanted("up"), _wanted("left"))),)
    d = replace(CLEAN, steps=replace(CLEAN.steps, uses=uses))
    assert descriptor_problems(d, TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)) == (
        "step plan: checklist: toy:swing has no side 'up'",)


def test_a_checklist_key_is_held_against_the_fields_values_only_where_it_lists_them():
    hop = EvidenceKind("toy:hop", (FieldSpec("side"),), ("turn",))
    d = replace(CLEAN, vocabulary=replace(CLEAN.vocabulary, evidence_kinds=CLEAN.vocabulary.evidence_kinds + (hop,)))
    d = replace(d, steps=replace(d.steps, uses=d.steps.uses + (
        StepUse("plan", "common", checklist=(_wanted("anywhere", "toy:hop"),)),)))
    assert descriptor_problems(d, TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)) == ()
