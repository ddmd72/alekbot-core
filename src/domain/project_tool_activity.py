"""A project turn's tool activity as plain text (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2 "Tool activity as text").

In project mode the history keeps no provider tool parts: a past turn is one user message and one model message whose
text is the turn's tool activity followed by the answer, so provider rotation keeps working and a past turn reads as a
record of what was done. The input is only the messages the delegation engine appended in THIS turn; only their
`tool_call` and `tool_response` parts are rendered (a result's declared `guidance` field, the project pilot's pointer,
is dropped: a pointer lives only in the turn that carries it; what of it a type keeps in the talk goes another way,
`guidance_fields`, `domain/turn_hints.py`). Text parts are never rendered, so the turn anchor, the keyed
running-jobs note and the provenance key (all text parts) never reach a stored turn. Results are kept in full, as
returned (untrusted-content wrappers included).
"""
import json
from typing import Any, Iterable, List, Optional

from .llm import Message

TOOL_CALL_PREFIX = "Tool call: "
TOOL_RESULT_PREFIX = "Tool result: "


def _args(args: Any) -> str:
    return json.dumps(args, ensure_ascii=False, default=str)


def _guidance(tool_response: Any) -> Optional[str]:
    """The declared `guidance` field `build_tool_turn` set beside a `result` string; None when there is none."""
    response = tool_response.get("response") if isinstance(tool_response, dict) else None
    if (isinstance(response, dict) and set(response) == {"result", "guidance"} and isinstance(response["result"], str)
            and isinstance(response["guidance"], str)):
        return response["guidance"]
    return None


def _result(tool_response: Any) -> str:
    """The result as the tool returned it: the `result` string `build_tool_turn` wraps, else the response as JSON."""
    response = tool_response.get("response") if isinstance(tool_response, dict) else tool_response
    if isinstance(response, dict) and _guidance(tool_response) is not None:
        return str(response["result"])
    if isinstance(response, dict) and set(response) == {"result"} and isinstance(response["result"], str):
        return response["result"]
    if isinstance(response, str):
        return response
    return json.dumps(response, ensure_ascii=False, default=str)


def render_tool_activity(messages: Iterable[Message]) -> str:
    """`Tool call: <name>(<args as JSON>)` / `Tool result: <result>` lines, one per part, in message and part order,
    separated by blank lines; an empty string when the turn called no tool."""
    lines: List[str] = []
    for message in messages:
        for part in message.parts:
            if part.tool_call is not None:
                lines.append(f"{TOOL_CALL_PREFIX}{part.tool_call.name}({_args(part.tool_call.args)})")
            elif part.tool_response is not None:
                # A declared `guidance` field is never stored (owner, 2026-12-05: a pointer lives only in the turn
                # that carries it); the result alone is kept.
                lines.append(f"{TOOL_RESULT_PREFIX}{_result(part.tool_response)}")
    return "\n\n".join(lines)


def guidance_fields(messages: Iterable[Message]) -> List[str]:
    """The guidance fields the results in `messages` carried, in message and part order."""
    found = (_guidance(part.tool_response) for message in messages for part in message.parts
             if part.tool_response is not None)
    return [text for text in found if text]


def build_turn_prompt_text(tool_activity: str, answer: str) -> str:
    """The text of a past turn's model message: the tool activity, a blank line, then the answer (the answer alone
    when the turn called no tool)."""
    return f"{tool_activity}\n\n{answer}" if tool_activity else answer
