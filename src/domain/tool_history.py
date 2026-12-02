"""Tool-history hygiene shared by the orchestrators that send a stored conversation (Smart's turn, the project fold).

`sanitize_tool_history(history)` drops orphan tool responses and an unanswered trailing tool call, and joins
consecutive messages of one role. Smart's turn and the fold of a project session (PROJECT_CHANNELS_RFC §5.5) both run
it, so a history they send is the same bytes: the fold's prefix must equal the last owner turn's for the provider cache
to hold. Known behaviour kept from Smart: a joined message extends the earlier message's `parts` list in place.
"""
from typing import List

from .llm import Message


def sanitize_tool_history(history: List[Message]) -> List[Message]:
    """Sanitize history to remove invalid tool interactions."""
    if not history:
        return history

    cleaned: List[Message] = []
    pending_tool_call = False
    for msg in history:
        has_tool_call = any(part.tool_call for part in msg.parts)
        has_tool_response = any(part.tool_response for part in msg.parts)

        if has_tool_response and not pending_tool_call:
            continue

        if cleaned and cleaned[-1].role == msg.role:
            prev = cleaned[-1]
            prev_has_response = any(part.tool_response for part in prev.parts)

            if prev_has_response:
                continue

            if has_tool_response:
                cleaned[-1] = msg
            else:
                prev.parts.extend(msg.parts)
            continue

        cleaned.append(msg)
        if has_tool_call:
            pending_tool_call = True
        if has_tool_response:
            pending_tool_call = False

    while cleaned:
        last = cleaned[-1]
        has_tool_call = any(part.tool_call for part in last.parts)
        has_tool_response = any(part.tool_response for part in last.parts)
        if has_tool_call and not has_tool_response:
            cleaned.pop()
            continue
        break

    return cleaned
