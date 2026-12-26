"""Line fields only old lines hold (`PlanFields.kept`, COACHING_PLATFORM_RFC §5.3.1), on the toy type: they stay readable and
come along with a line taken over, and no line gets one any more. Every value is invented."""
from dataclasses import replace

from src.domain.coaching.api import FieldKind, FieldSpec
from src.domain.coaching.outline import read_outline
from src.domain.coaching.records import PlanRecord
from src.domain.coaching.names import RecordKind
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import env

NAMED = toy.cover_descriptor()
FIELDS = replace(NAMED.vocabulary.plan_fields, kept=("tempo",),
                 line_fields=(*NAMED.vocabulary.plan_fields.line_fields, FieldSpec("tempo", FieldKind.ENUM, ("slow", "quick"))))


def _type(**changes):
    return replace(NAMED, vocabulary=replace(NAMED.vocabulary, plan_fields=replace(FIELDS, **changes)))


OLD = PlanRecord(env("plan-1", RecordKind.PLAN), "unit_plan", "u1", 1, outline=({"what": "toy stand", "tempo": "slow"},))


def test_the_tool_does_not_offer_a_field_no_line_gets_any_more():
    line = build_coaching_declaration(_type())["parameters"]["properties"]["records"]["items"]["properties"]["outline"]
    assert "tempo" not in line["items"]["properties"] and "sides" in line["items"]["properties"]


def test_one_sent_all_the_same_is_left_out_with_a_word():
    read = read_outline(_type(), [{"what": "toy hop", "tempo": "quick"}], None)
    assert read.lines == ({"what": "toy hop"},) and read.dropped == ("line 1: tempo: a line no longer takes this field",)


def test_a_line_taken_over_brings_it_along_and_loses_it_only_to_a_null():
    kept, tried, gone = ({"line": 1, "what": "toy lean"}, {"line": 1, "tempo": "quick"}, {"line": 1, "tempo": None})
    assert read_outline(_type(), [kept], OLD).lines == ({"what": "toy lean", "tempo": "slow"},)
    read = read_outline(_type(), [tried], OLD)
    assert read.lines == ({"what": "toy stand", "tempo": "slow"},) and len(read.dropped) == 1
    read = read_outline(_type(), [gone], OLD)
    assert read.lines == ({"what": "toy stand"},) and not read.dropped


def test_startup_refuses_a_kept_field_nobody_declared_and_one_a_line_would_need():
    assets = TypeAssets(toy.SKILLS, toy.TEXTS)
    assert descriptor_problems(_type(), assets) == ()
    assert any("kept: 'gone' is no declared line field" in p for p in descriptor_problems(_type(kept=("gone",)), assets))
    needs = _type(line_needs=(("sides", ("tempo",)),))
    assert any("'tempo' is a field no line gets any more" in p for p in descriptor_problems(needs, assets))
