"""The text one `*_context` key adds to a model message's full_text (ConversationHandler._prepare_history_texts). Pure.

The drive's key renders as one readable line per file (drive_history.py); every other key as its compact JSON block.
The evals that seed history (scripts/validation/drive_routing_probe.py, drive_eval/specialist_ab.py) call the same
function, so their seeds stay in the shape production stores.

A project turn is stored with its tool activity, which later requests send before the answer: `context_missing_from`
leaves out the entries that only repeat a tool result kept there.
"""
from __future__ import annotations

import json
from typing import Any, Dict

from .drive_history import DRIVE_CONTEXT_KEY, drive_history_lines
from .email_ref import EMAIL_FILE_CONTEXT_KEY

# The keys whose entries repeat text of the tool result itself, and the field holding that text: a web specialist's
# report, an attachment's label (which carries its ref). The other keys are digests in words of their own (what was done
# with a drive file, a mail search's list), so no text of the activity stands for them.
_REPEATED_FIELD: Dict[str, str] = {"web_search_context": "result", EMAIL_FILE_CONTEXT_KEY: "label"}


def history_context_block(key: str, value: Any) -> str:
    """The block for one metadata key; "" when the key is not a `*_context` key or there is nothing to render."""
    if not key.endswith("_context") or not value:
        return ""
    if key == DRIVE_CONTEXT_KEY:
        return "\n".join(drive_history_lines(value))
    return json.dumps({key: value}, ensure_ascii=False, separators=(",", ":"))


def context_missing_from(tool_activity: str, key: str, value: Any) -> Any:
    """`value` (the engine's list for one key: an entry, or a list of entries, per tool result) without the entries
    whose text stands word for word in `tool_activity`, the activity the turn is stored with (PROJECT_CHANNELS_RFC
    §5.2; "" for a chat, which keeps none). The text is compared, not the fact that a tool ran, so an entry the
    activity lost or changed stays; any other key or shape is returned as it is."""
    field = _REPEATED_FIELD.get(key)
    if field is None or not tool_activity or not isinstance(value, list):
        return value

    def held(entry: Any) -> bool:
        text = entry.get(field) if isinstance(entry, dict) else None
        return isinstance(text, str) and bool(text) and text in tool_activity

    kept = [[e for e in item if not held(e)] if isinstance(item, list) else item for item in value if not held(item)]
    return [item for item in kept if item]
