"""The `send_call_to_project` tool of a tutor call (domain/voice_call_to_project.py): a declaration with no argument,
and the answer the relay gives, a tool note the model reads."""
from src.domain.voice_call_to_project import (
    SEND_CALL_TO_PROJECT,
    SEND_CALL_TO_PROJECT_OK,
    send_call_to_project_tool_declaration,
)


def test_the_declaration_takes_no_argument():
    declaration = send_call_to_project_tool_declaration()

    assert declaration["name"] == SEND_CALL_TO_PROJECT == "send_call_to_project"
    assert declaration["parameters"] == {"type": "object", "properties": {}}
    # What the call is for comes before when to call it.
    description = declaration["description"]
    assert description.startswith("Sends this whole call to the learner's Learning project when the call ends.")
    assert description.index("The call's own text is the only account") < description.index("Call this when")


def test_the_answer_is_a_tool_note_that_asks_for_a_short_word_to_the_learner():
    assert SEND_CALL_TO_PROJECT_OK.startswith("Tool note: marked.")
    assert "tell them in a few words that it goes when the call ends" in SEND_CALL_TO_PROJECT_OK
