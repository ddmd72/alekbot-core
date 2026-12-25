"""The pure half of text arguments (`domain/text_arguments.py`, decisions/claude_list_arguments_as_text.md)."""
import copy
import json

from src.domain.text_arguments import (UnreadArgument, declare_as_text, read_from_text, text_argument_names,
                                       write_as_text)

_PARAMETERS = {"type": "object", "required": ["step", "records"], "properties": {
    "records": {"type": "array", "description": "The writes.", "items": {"type": "object"}},
    "step": {"type": "string"},
    "plan": {"type": "object", "properties": {"why": {"type": "string", "description": "чому саме так"}}},
}}


def test_only_the_tools_that_name_text_arguments_are_listed():
    tools = [{"name": "a", "text_arguments": ["records"]}, {"name": "b"}, {"name": "c", "text_arguments": []}]
    assert text_argument_names(tools) == {"a": ("records",)}


def test_a_named_property_is_declared_as_a_string_with_its_schema_in_the_description():
    before = copy.deepcopy(_PARAMETERS)
    declared = declare_as_text(_PARAMETERS, ["records", "plan", "absent"])
    assert _PARAMETERS == before
    assert list(declared["properties"]) == ["records", "step", "plan"]
    assert declared["required"] == ["step", "records"] and declared["properties"]["step"] == {"type": "string"}
    assert declared["properties"]["records"] == {"type": "string", "description": (
        "The writes.\n\nGiven as text: a JSON array, written out in plain letters, that fits this schema:\n"
        '{"type": "array", "items": {"type": "object"}}')}
    assert declared["properties"]["plan"] == {"type": "string", "description": (
        "Given as text: a JSON object, written out in plain letters, that fits this schema:\n"
        '{"type": "object", "properties": {"why": {"type": "string", "description": "чому саме так"}}}')}


def test_a_named_string_is_read_into_its_value_and_the_input_is_left_alone():
    args = {"records": '[{"word": "хліб\nі сіль"}]', "plan": '{"why": "так"}', "step": "[1]"}
    before = dict(args)
    read, unread = read_from_text(args, ["records", "plan", "absent"])
    assert read == {"records": [{"word": "хліб\nі сіль"}], "plan": {"why": "так"}, "step": "[1]"}
    assert unread == () and args == before


def test_what_holds_no_list_or_object_stays_the_string_it_is():
    args = {"records": '[{"word": ', "evidence": "", "plan": '"слово"'}
    read, unread = read_from_text(args, ["records", "evidence", "plan"])
    assert read == args
    assert unread == (UnreadArgument("records", 10, 10), UnreadArgument("evidence", 0, 0), UnreadArgument("plan", 0, 7))


def test_a_value_that_is_no_string_and_args_that_are_no_object_come_back_as_they_are():
    assert read_from_text({"records": [1]}, ["records"]) == ({"records": [1]}, ())
    assert read_from_text(None, ["records"]) == (None, ())
    assert write_as_text(None, ["records"]) is None


def test_a_named_list_or_object_is_written_as_text_in_plain_letters():
    args = {"records": [{"word": "хліб"}], "step": "intake", "other": [1], "plan": "так"}
    written = write_as_text(args, ["records", "plan"])
    assert written == {"records": '[{"word": "хліб"}]', "step": "intake", "other": [1], "plan": "так"}
    assert json.loads(written["records"]) == args["records"] and args["records"] == [{"word": "хліб"}]
