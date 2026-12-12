"""A tutor call's request to go to the learner's Learning project (`send_call_to_project`).

The learner can send a tutor call to their project with the button on the call page after the call, or by asking Lelik
during it. The second way is this tool: it takes no argument, and the relay answers it at once with
`SEND_CALL_TO_PROJECT_OK`, marks the call, and starts the reply that tells the learner (a tool result is never spoken by
itself). Nothing is sent mid-call: the mark travels with the call's end report (`submit_transcript(...,
send_to_project=True)`), and the main service builds the file from the call's own turns. Asking twice marks the call
once. The relay answers a call of a response the caller cut with the cancelled-call text instead, and leaves the call
unmarked: the learner did not finish asking.
"""
from typing import Any, Dict

# The tool the tutor session declares and the answer the relay gives every call it accepts.
SEND_CALL_TO_PROJECT = "send_call_to_project"
SEND_CALL_TO_PROJECT_OK = (
    "Tool note: marked. When this call ends, the whole call goes to the learner's Learning project as text, and the "
    "project reviews it there. Nothing else is needed from you or the learner: tell them in a few words that it goes "
    "when the call ends, and go on where you were."
)

_DESCRIPTION = (
    "Sends this whole call to the learner's Learning project when the call ends. The project keeps the call as text, "
    "word for word, and a review there reads it line by line: it records which lesson phrases the learner said before "
    "you said them, and answers the learner in the project's channel. The call's own text is the only account that "
    "review can judge from; a retelling loses who said what first, which is the one thing it judges, so a lesson never "
    "reaches the project any other way. Call this when the learner asks for the call or the lesson to go to their "
    "project, in any words: it is their decision, the same as the button on the call page after the call. It takes no "
    "argument and is answered at once; the call goes on, the sending happens when it ends, and asking again still "
    "sends it once."
)


def send_call_to_project_tool_declaration() -> Dict[str, Any]:
    """The tool in the neutral shape the realtime adapters wrap (the adapter adds `"type": "function"`). No arguments:
    an object schema with empty `properties`, the shape the text tools with no argument use
    (`infrastructure/external_task_tools.py`)."""
    return {
        "name": SEND_CALL_TO_PROJECT,
        "description": _DESCRIPTION,
        "parameters": {"type": "object", "properties": {}},
    }
