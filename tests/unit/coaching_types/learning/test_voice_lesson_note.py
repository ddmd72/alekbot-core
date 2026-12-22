"""The `lesson_note` tool of a tutor call (domain/coaching_types/learning/voice_lesson_note.py): its declaration and the
parsing of its one
argument. The relay answers every call; parsing decides only whether a note is kept."""
import json

import pytest

from src.domain.coaching_types.learning.voice_lesson_note import (
    LESSON_NOTE,
    LESSON_NOTE_OK,
    NOTE,
    lesson_note_tool_declaration,
    parse_lesson_note,
)


def test_the_declaration_takes_one_required_string_note():
    declaration = lesson_note_tool_declaration()

    assert declaration["name"] == LESSON_NOTE == "lesson_note"
    assert declaration["parameters"]["required"] == [NOTE]
    assert list(declaration["parameters"]["properties"]) == [NOTE]
    assert declaration["parameters"]["properties"][NOTE]["type"] == "string"
    # The description is the owner's text, said to the model: what the note is for comes before the rule.
    assert declaration["description"].startswith("Your private notebook for this lesson.")
    assert LESSON_NOTE_OK == "ok"


def test_the_description_places_a_note_after_the_spoken_reply_and_promises_no_answer():
    description = lesson_note_tool_declaration()["description"]

    # A note written before the reply, or one the model waits on, delays what the learner hears.
    assert "after your spoken reply, at the end of the same response" in description
    assert "nothing waits for it" in description and "answered at once" not in description


def test_a_note_is_kept_stripped():
    assert parse_lesson_note(json.dumps({NOTE: "  note one \n"})) == "note one"


@pytest.mark.parametrize("arguments", [
    None,
    {"note": "note one"},            # not a JSON string
    "{not json",
    json.dumps(["note one"]),
    json.dumps({}),
    json.dumps({NOTE: 7}),
    json.dumps({NOTE: "   "}),
])
def test_a_malformed_or_blank_note_keeps_nothing(arguments):
    assert parse_lesson_note(arguments) is None
