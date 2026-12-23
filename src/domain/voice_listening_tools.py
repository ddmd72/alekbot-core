"""The two tools with which a tutor call keeps a listening text off the learner's screen
(VOICE_CALL_LIVE_TEXT_RFC §4.12).

The call page prints what Lelik says in step with his voice, so a task meant for the ear alone would be read. Before
reading such a text Lelik calls `close_listening_text(text)`; the pacer then keeps its words back wherever they are
spoken (`LiveTextPacer.close_text`), and the page shows a mark in their place. `open_listening_text()` sends them to
the page.

Why the text travels in the call: no provider speaks after a tool call until the relay asks for the next reply, so a
call made before the reading is answered before the first word of it exists; and since the relay knows the words, it
tells the text from the questions on it, from a second reading and from a reading resumed after an interruption without
any further call that Lelik would have to time.

The relay declares both tools itself, on a tutor call that shows live text, and answers them itself: the text is kept
back on the relay, so no other deploy unit has to agree. Nothing here is ever logged as text.
"""
import json
from typing import Any, Dict, List

CLOSE_LISTENING_TEXT = "close_listening_text"
OPEN_LISTENING_TEXT = "open_listening_text"
LISTENING_TOOLS = frozenset({CLOSE_LISTENING_TEXT, OPEN_LISTENING_TEXT})
TEXT = "text"

# The relay's answers. The first two answer a close: before the reading, and in a response that had read it already.
TEXT_CLOSED = (
    "Tool note: closed. None of its words will show on the learner's screen. Read it now, word for word; your questions "
    "on it are shown."
)
TEXT_CLOSED_LATE = (
    "Tool note: closed, but you had read it before this call, so the learner may have seen its beginning. Go on with your "
    "questions; do not read it again unless the learner asks."
)
TEXT_OPENED = "Tool note: opened. The learner sees the text now."
TEXT_NOT_OPENED = (
    "Tool note: not opened. The learner has said nothing since you read it. Open it once they have answered your questions."
)

_CLOSE_DESCRIPTION = (
    "Closes a listening text, one the learner has to understand by ear. The learner's screen prints your words as you say "
    "them, so without this a listening task is a reading task. While a text is closed, its words stay off the screen and "
    "a mark stands in their place; everything else you say, your questions on the text included, is printed as usual. "
    "Call this before the first word of the text, and read it only after the answer comes. Give the whole text exactly as "
    "you will read it: the screen knows what to keep back by these words. Reading it again, whole or in part, needs no "
    "new call as long as the words are the same; a changed version is a new text. It stays closed until you open it with "
    "open_listening_text."
)
_TEXT_DESCRIPTION = "The whole text, word for word as you will read it aloud: no introduction and no questions."
_OPEN_DESCRIPTION = (
    "Opens the closed listening text: its words appear on the learner's screen where you read them, so the learner can "
    "check what they heard. Call it once the learner has answered your questions on the text, or when they ask to see it. "
    "A text you never open stays closed until the call ends."
)


def listening_tool_declarations() -> List[Dict[str, Any]]:
    """Both tools in the neutral shape the realtime adapters wrap (the adapter adds `"type": "function"`)."""
    return [
        {"name": CLOSE_LISTENING_TEXT, "description": _CLOSE_DESCRIPTION,
         "parameters": {"type": "object",
                        "properties": {TEXT: {"type": "string", "description": _TEXT_DESCRIPTION}},
                        "required": [TEXT]}},
        {"name": OPEN_LISTENING_TEXT, "description": _OPEN_DESCRIPTION,
         "parameters": {"type": "object", "properties": {}}},
    ]


def parse_listening_text(arguments: Any) -> str:
    """The text a close call's `arguments` JSON string carries; "" when there is none to read. The text is closed either
    way: an empty one means only that the whole next reply is kept back."""
    try:
        parsed = json.loads(arguments)
    except (TypeError, ValueError):
        return ""
    text = parsed.get(TEXT) if isinstance(parsed, dict) else None
    return text if isinstance(text, str) else ""
