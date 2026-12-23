"""A project type's own key in the answer object (`src/domain/answer_field.py`): what a type may declare, the text the
model reads, and what a run's end says of each key."""
import pytest

import src.utils.llm_response_parser as parser
from src.agents.core.smart_response_agent import SmartResponseAgent
from src.domain.answer_field import (
    ANSWER_OBJECT_KEYS, AnswerField, AnswerOutcome, FieldAnswer, answer_field_schema, check_answer_fields,
    field_answers, render_answer_fields, values_from_answer,
)
from src.domain.turn_note import NOTE_KEYS

SHED = AnswerField("shed_state", "Where the shed work stands. Code shows it at the next turn.")
TOOLS = AnswerField("tool_list", "The tools still to buy.")
BOTH = (SHED, TOOLS)


@pytest.mark.parametrize("name", sorted(ANSWER_OBJECT_KEYS))
def test_a_name_in_use_in_the_answer_object_is_refused(name):
    with pytest.raises(ValueError, match="already in use"):
        AnswerField(name, "Text.")


def test_the_names_in_use_are_those_of_the_project_schema_and_of_the_reader():
    in_schema = set(SmartResponseAgent._PROJECT_RESPONSE_SCHEMA["properties"])
    assert ANSWER_OBJECT_KEYS == in_schema | set(parser._ENVELOPE_KEYS) | set(parser._GROK_SHAPE_KEYS) | {"response"}


@pytest.mark.parametrize("name", ["", "Shed", "shed-state", "1shed", "shed state", "_shed", "shed\n"])
def test_a_name_that_is_no_plain_key_is_refused(name):
    with pytest.raises(ValueError, match="lower-case"):
        AnswerField(name, "Text.")


def test_a_key_without_a_description_is_refused():
    with pytest.raises(ValueError, match="no description"):
        AnswerField("shed_state", "  \n")


def test_a_name_declared_twice_is_refused():
    check_answer_fields(BOTH)
    with pytest.raises(ValueError, match="'shed_state' is declared twice"):
        check_answer_fields((*BOTH, AnswerField("shed_state", "Another text.")))


def test_the_schema_property_is_a_string_never_empty():
    assert answer_field_schema(SHED) == {"type": "string", "minLength": 1, "description": SHED.description}


def test_the_prompt_block_names_each_key_with_its_text_and_places_it_beside_the_notes():
    block = render_answer_fields(BOTH)
    assert f'shed_state: """{SHED.description}"""' in block and f'tool_list: """{TOOLS.description}"""' in block
    assert all(key in block for key in NOTE_KEYS) and "one answer object" in block
    assert block.count("{") == block.count("}") == 1
    assert render_answer_fields(()) == ""


def test_each_value_is_read_alone_and_only_a_string_with_text_counts():
    answer = {"shed_state": "roof", "tool_list": 3, "full_response": "Hi"}
    assert values_from_answer(answer, BOTH) == {"shed_state": "roof"}
    assert values_from_answer({"shed_state": " ", "tool_list": None}, BOTH) == {}


@pytest.mark.parametrize("asked, values, expected", [
    (NAMES := frozenset({"shed_state", "tool_list"}), {"shed_state": "roof"},
     (FieldAnswer(AnswerOutcome.GIVEN, "roof"), FieldAnswer(AnswerOutcome.MISSING))),
    (NAMES, None, (FieldAnswer(AnswerOutcome.NO_REPLY),) * 2),
    (None, None, (FieldAnswer(AnswerOutcome.NO_REPLY),) * 2),
    (frozenset({"shed_state"}), {"shed_state": "roof", "tool_list": "saw"},
     (FieldAnswer(AnswerOutcome.GIVEN, "roof"), FieldAnswer(AnswerOutcome.NOT_ASKED))),
    (frozenset(), None, (FieldAnswer(AnswerOutcome.NOT_ASKED),) * 2),
])
def test_what_a_runs_end_says_of_each_key(asked, values, expected):
    assert field_answers(BOTH, asked, values) == dict(zip(("shed_state", "tool_list"), expected))
