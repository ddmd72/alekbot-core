"""Errands from a phone call: `send_to_chat` (VOICE_COMPANION_RFC §4.15.2, revised 2026-10-29).

`send_to_chat` is a top-level tool of the realtime session, next to `delegate_to_specialist`: something
the caller wants in their chat. Alek finds or makes it and posts it there; Lelik does not hear back.
Internally it is one more delegation, the errand intent of the same name (ASYNC, through the Alek gateway),
so the main service, Smart's side and the logs use one word. The relay treats it differently from a
question: no dispatch filler, no waiting notes, no abandon at call end.

The names live here because services/ may not import infrastructure/ (the manifest reads them from here
too, so they have one source).
"""
from typing import Any, Dict, FrozenSet, Mapping, Optional, Sequence

# The tool the session declares and the internal intent it runs as: one vocabulary.
SEND_TO_CHAT = "send_to_chat"
SEND_TO_CHAT_INTENT = SEND_TO_CHAT
# The tool's one argument.
SEND_TO_CHAT_REQUEST = "request"

# The `run_origin` the Alek gateway sets on the run it routes to the Router: a question asked on the line (`ask_alek`)
# and an errand (`send_to_chat`). Both are the owner's own request in a call; the drive notes and the external task
# queue read them from here, by exact value.
ASK_ALEK_RUN_ORIGIN = "voice:ask_alek"
SEND_TO_CHAT_RUN_ORIGIN = "voice:send_to_chat"
VOICE_RUN_ORIGINS: FrozenSet[str] = frozenset({ASK_ALEK_RUN_ORIGIN, SEND_TO_CHAT_RUN_ORIGIN})

# What the owner himself said on the call (owner decision A2, PROJECT_INBOX_RFC §4.3): the Alek gateway puts it on the
# context of the run it routes, built by code from the structured call context (`call_owner_words`), so the projects
# specialist stores it as the quote of an item that rests on his words. A model never writes it.
CALL_OWNER_WORDS_KEY = "call_owner_words"
_OWNER_ROLE = "user"


def call_owner_words(request: str, call_context: Sequence[Any]) -> str:
    """The owner's own words on a call: the texts of the call context's `user`-role exchanges, one per line, in call
    order. With none, Lelik's request (`request`, already stripped of the delegation timestamp) stands in, still as his
    words. Never the gateway's header, the caveat line, Lelik's lines or Lelik's note: none of them is his."""
    lines = [str(e.get("text") or "").strip() for e in call_context
             if isinstance(e, Mapping) and e.get("role") == _OWNER_ROLE]
    owner_lines = [line for line in lines if line]
    return "\n".join(owner_lines) if owner_lines else request.strip()


def delegation_arguments(tool_name: Optional[str], arguments: Mapping[str, Any]) -> Dict[str, Any]:
    """The `delegate_to_specialist` arguments a session tool call runs as. `send_to_chat(request)` becomes the
    errand intent with the request as its query; any other tool's arguments pass through unchanged."""
    if tool_name == SEND_TO_CHAT:
        return {"intent": SEND_TO_CHAT_INTENT, "query": str(arguments.get(SEND_TO_CHAT_REQUEST) or "")}
    return dict(arguments)


def is_errand(arguments: Mapping[str, Any]) -> bool:
    return arguments.get("intent") == SEND_TO_CHAT_INTENT
