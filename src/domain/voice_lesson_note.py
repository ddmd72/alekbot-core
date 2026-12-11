"""Lelik's lesson notes in a tutor call (alek-ops `alekbot/designs/learning_type_build_plan.md` § 2.7).

During a tutor call the session offers one more tool, `lesson_note(note)`: Lelik's private notebook. The relay answers
each call at once with `LESSON_NOTE_OK`, starts no response for it (the note rides in the same response as the spoken
reply) and never delegates it. The note stays in the provider session's history, so Lelik sees his own earlier notes;
it also travels to the call page as a `note` line, so the page's «В проект» button sends it, between the lines of the
conversation, to the project that plans the learner's lessons. The page keeps notes out of the live view.

The description is the owner's text (alek-ops `alekbot/designs/learning_call_texts_draft.md` T1), with one change
from the texts' review: when to write a note (after the spoken reply, at the end of the same response, waited on by
nothing) in place of "answered at once".
"""
import json
from typing import Any, Dict, Optional

# The tool the tutor session declares, its one argument, and the answer the relay gives every call.
LESSON_NOTE = "lesson_note"
NOTE = "note"
LESSON_NOTE_OK = "ok"

_DESCRIPTION = (
    "Your private notebook for this lesson. What you write here is never spoken or shown to the learner. Write it after "
    "your spoken reply, at the end of the same response; it needs no answer and nothing waits for it. After the call "
    "the learner may send the whole conversation, with your "
    "notes between the lines, to the project that plans their lessons. A model there reads it to decide what the "
    "learner can now say on their own, what to bring back, and what to ask of you next time. It sees what was said "
    "but not why you did what you did; your notes are the only place that why survives, and you will see your own "
    "earlier notes later in this call. Write one whenever you conclude something about the learner or the lesson: "
    "what they produced on their own and what you had to give them, what they misheard or mispronounced, why you "
    "changed the topic, the pace or the language, what you would do differently. One or two sentences each, never "
    "mentioned aloud."
)
_NOTE_DESCRIPTION = "What you concluded and why, in one or two sentences."


def lesson_note_tool_declaration() -> Dict[str, Any]:
    """The tool in the neutral shape the realtime adapters wrap (the adapter adds `"type": "function"`)."""
    return {
        "name": LESSON_NOTE,
        "description": _DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {NOTE: {"type": "string", "description": _NOTE_DESCRIPTION}},
            "required": [NOTE],
        },
    }


def parse_lesson_note(arguments: Any) -> Optional[str]:
    """The note a tool call's `arguments` JSON string carries, stripped; None on bad JSON, a missing or non-string
    `note`, or blank text. The relay answers the call either way; None only means nothing is kept."""
    if not isinstance(arguments, str):
        return None
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    note = parsed.get(NOTE)
    if not isinstance(note, str) or not note.strip():
        return None
    return note.strip()
