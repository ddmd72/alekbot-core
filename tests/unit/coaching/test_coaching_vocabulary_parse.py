"""A type's vocabulary from its data (`src/domain/coaching/vocabulary_parse.py`, COACHING_PLATFORM_RFC §5.5.1, §5.5.2):
the toy's `coaching/vocabulary.yaml` is parsed as a shipped type's will be; bad data fails, naming where."""
import pytest

from src.domain.coaching.extension.vocabulary import FieldKind, KeyKind, Layer, MergeRule
from src.domain.coaching.names import Practice
from src.domain.coaching.vocabulary_parse import parse_vocabulary
from tests.fixtures.coaching_types.toy import VOCABULARY


def test_the_toys_data_parses_into_its_vocabulary():
    level = VOCABULARY.attribute("toy:level")
    assert (level.layer, level.merge, level.standing.levels, level.standing.override_steps) == (
        Layer.BELIEF, MergeRule.STANDING, ("stated", "tested"), ("toy:shift",))
    assert VOCABULARY.attribute("toy:skill_label").key_kind is KeyKind.KEYED_OPEN
    assert VOCABULARY.attribute("toy:check_result").anchor_values == (("result", "flat"),)
    drill = VOCABULARY.evidence_kind("toy:drill")
    assert [(f.name, f.kind, f.values) for f in drill.fields] == [("reps", FieldKind.NUMBER, ()),
                                                                  ("side", FieldKind.ENUM, ("left", "right"))]
    assert VOCABULARY.break_kinds[0].practice is Practice.NONE and VOCABULARY.origins[0].presence is False
    assert VOCABULARY.plan_fields.line_fields[0].kind is FieldKind.TEXT


def test_an_attributes_parts_take_their_own_fields():
    v = parse_vocabulary({"attributes": [{"key": "toy:week", "layer": "given", "key_kind": "parts",
                                          "parts": ["days", "mood"],
                                          "part_fields": {"mood": [{"name": "value", "kind": "enum",
                                                                    "values": ["up", "down"]}]}}]})
    week = v.attribute("toy:week")
    assert week.fields_for("mood")[0].values == ("up", "down") and week.fields_for("days")[0].name == "text"


@pytest.mark.parametrize("data, problem", [
    ({"attribute": []}, "vocabulary: unknown key 'attribute'"),
    ({"attributes": [{"layer": "given"}]}, "vocabulary.attributes[0]: missing 'key'"),
    ({"attributes": [{"key": "toy:a", "layer": "mood"}]},
     "vocabulary.attributes[0].layer: 'mood' is none of domain, belief, given, process"),
    ({"attributes": [{"key": "toy:a", "layer": "given", "anchor_values": [["result"]]}]},
     "vocabulary.attributes[0].anchor_values[0]: a field and a value"),
    ({"evidence_kinds": [{"id": "toy:e", "fields": [{"name": "n", "kind": "count"}], "sources": ["turn"]}]},
     "vocabulary.evidence_kinds[0].fields[0].kind: 'count' is none of"),
    ({"break_kinds": [{"id": "toy:b", "practice": "lots", "practice_may_change": False, "open_note": False}]},
     "vocabulary.break_kinds[0].practice: 'lots' is none of"),
    ({"sources": "turn"}, "vocabulary.sources: a list, got 'turn'"),
    ([], "vocabulary: a mapping"),
])
def test_bad_data_fails_naming_where(data, problem):
    with pytest.raises(ValueError) as refused:
        parse_vocabulary(data)
    assert str(refused.value).startswith(problem)
