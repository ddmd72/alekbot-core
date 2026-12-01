"""A project turn's tool activity as plain text (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2 "Tool activity as text").

In project mode the history keeps no provider tool parts: a past turn is one user message and one model message whose
text is the turn's tool activity followed by the answer, so provider rotation keeps working and a past turn reads as a
record of what was done. The input is only the messages the delegation engine appended in THIS turn; only their
`tool_call` and `tool_response` parts are rendered. Text parts are never rendered, so the turn anchor, the keyed
running-jobs note and the provenance key (all text parts) never reach a stored turn. Results are kept in full, as
returned (untrusted-content wrappers included) — unless the model chose a short form for one of them
(`PROJECT_TOOL_RESULT_SELECTION`, §5.2 "Trimming tool results"): then only the PROMPT text carries the short form; the
full activity text is always rendered too and stays in the stored turn.
"""
import json
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

from .llm import Message

TOOL_CALL_PREFIX = "Tool call: "
TOOL_RESULT_PREFIX = "Tool result: "
TOOL_RESULT_SHORT_PREFIX = "Tool result (short form): "

TOOL_RESULT_CHOICES_FIELD = "tool_result_choices"
KEEP_FULL = "full"
KEEP_SHORT = "short"

TOOL_RESULT_CHOICES_DESCRIPTION = (
    "Later turns of this project read this turn's tool results from the project's history, and a result kept in full "
    "stays in it on each of those turns: a long history reaches the fold ceiling sooner, and the fold then compresses "
    "everything, not just this result. A short form is what they read instead; until this stretch of the project is "
    "folded, the short form is all later turns will see of it. This field is where you decide, once, now, while the "
    "results are fresh. List this turn's tool results in the order they appear in this turn, numbered from 1, errors "
    "and empty results included, and for each give the tool's name and say 'full' or 'short'. Choose 'short' for a "
    "result whose substance your answer or the short form itself will carry, and write the short form: what the "
    "result was and what mattered in it. Choose 'full' for a result that later turns are likely to need word for word, "
    "or whose details you cannot reduce without losing something that matters. A result you leave out of the list is "
    "kept in full. Leave the list empty when no tool was called this turn."
)

# The Claude tools path never shows the model the response schema (`deliver_response` takes one string), so there the
# field and its item shape are named in a keyed note instead (Smart adds it only on that path).
TOOL_RESULT_CHOICES_NOTE = (
    f"Your reply's JSON object has one more field, `{TOOL_RESULT_CHOICES_FIELD}`: an array with one item per tool "
    'result you choose about, each item {"tool": "<name>", "result": n, "keep": "full"|"short", "short_form": "..."}. '
    + TOOL_RESULT_CHOICES_DESCRIPTION
)


def tool_result_choices_schema() -> Dict[str, Any]:
    """The response-schema property for the choice (Smart adds it in a project turn behind the switch)."""
    return {
        "type": "array",
        "description": TOOL_RESULT_CHOICES_DESCRIPTION,
        "items": {
            "type": "object",
            "required": ["tool", "result", "keep", "short_form"],
            "properties": {
                "tool": {"type": "string", "description": "The name of the tool that returned the result."},
                "result": {"type": "integer", "description": "The result's number in this turn, from 1."},
                "keep": {"type": "string", "enum": [KEEP_FULL, KEEP_SHORT]},
                "short_form": {"type": "string", "description": "What the result was and what mattered in it; empty for 'full'."},
            },
        },
    }


@dataclass(frozen=True)
class ToolResultChoice:
    """The model's choice for one tool result: `short_form` set means the prompt text carries it instead of the result,
    but only when `tool` names the tool that returned the result at that number (a skipped number cannot shift a short
    form onto another result)."""
    short_form: Optional[str]
    tool: str = ""


def parse_tool_result_choices(raw: Any) -> Dict[int, ToolResultChoice]:
    """Result number (from 1) -> choice, from the model's `tool_result_choices` value. Anything unusable is skipped,
    and a skipped or missing choice means the result stays in full: a drop needs a number and a non-empty short form,
    so a malformed answer can never lose a result from the prompt."""
    choices: Dict[int, ToolResultChoice] = {}
    if not isinstance(raw, list):
        return choices
    for item in raw:
        if not isinstance(item, dict):
            continue
        number, keep, short = item.get("result"), item.get("keep"), item.get("short_form")
        tool = item.get("tool")
        if isinstance(number, bool) or not isinstance(number, int):
            continue
        if keep == KEEP_SHORT and isinstance(short, str) and short.strip() and isinstance(tool, str) and tool:
            choices[number] = ToolResultChoice(short_form=short.strip(), tool=tool)
        else:
            choices[number] = ToolResultChoice(short_form=None)
    return choices


def _args(args: Any) -> str:
    return json.dumps(args, ensure_ascii=False, default=str)


def _result(tool_response: Any) -> str:
    """The result as the tool returned it: the `result` string `build_tool_turn` wraps, else the response as JSON."""
    response = tool_response.get("response") if isinstance(tool_response, dict) else tool_response
    if isinstance(response, dict) and set(response) == {"result"} and isinstance(response["result"], str):
        return response["result"]
    if isinstance(response, str):
        return response
    return json.dumps(response, ensure_ascii=False, default=str)


def render_tool_activity(messages: Iterable[Message],
                         choices: Optional[Dict[int, ToolResultChoice]] = None) -> str:
    """`Tool call: <name>(<args as JSON>)` / `Tool result: <result>` lines, one per part, in message and part order,
    separated by blank lines; an empty string when the turn called no tool.

    With `choices` (the prompt text of a turn whose model chose), the n-th tool result (from 1, in part order) with a
    short form renders as `Tool result (short form): <short form>`, provided the choice's `tool` is that result's tool
    name. A result with no choice, an unknown number, a choice without a short form or one naming another tool stays
    in full: omission and mismatch never drop anything."""
    lines: List[str] = []
    result_number = 0
    for message in messages:
        for part in message.parts:
            if part.tool_call is not None:
                lines.append(f"{TOOL_CALL_PREFIX}{part.tool_call.name}({_args(part.tool_call.args)})")
            elif part.tool_response is not None:
                result_number += 1
                choice = (choices or {}).get(result_number)
                name = tool_response.get("name") if isinstance(tool_response := part.tool_response, dict) else None
                if choice is not None and choice.short_form and choice.tool == name:
                    lines.append(f"{TOOL_RESULT_SHORT_PREFIX}{choice.short_form}")
                else:
                    lines.append(f"{TOOL_RESULT_PREFIX}{_result(part.tool_response)}")
    return "\n\n".join(lines)


def build_turn_prompt_text(tool_activity: str, answer: str) -> str:
    """The text of a past turn's model message: the tool activity, a blank line, then the answer (the answer alone
    when the turn called no tool)."""
    return f"{tool_activity}\n\n{answer}" if tool_activity else answer
