"""A member's message in a project channel, as the project session stores and sends it.

A member is not the owner: their words are outside content. The history sends the author's label outside the untrusted
wrapper and the text inside it (as the project inbox sends an item), so the text cannot pose as the owner or as the
system. The text is capped at store time: one message never grows the session's prefix without bound.
"""
from .project_inbox import TEXT_MAX_CHARS
from .untrusted_text import wrap_untrusted

MEMBER_TEXT_MAX_CHARS = TEXT_MAX_CHARS    # the size of one inbox item: one member message weighs no more


def cap_member_text(text: str) -> str:
    """The text, cut to `MEMBER_TEXT_MAX_CHARS` with a closing ellipsis when it was longer."""
    if len(text) <= MEMBER_TEXT_MAX_CHARS:
        return text
    return text[:MEMBER_TEXT_MAX_CHARS - 1].rstrip() + "…"


def member_prompt_text(name: str, text: str, nonce: str) -> str:
    """`name: ` and the text inside the chat-store wrapper (the nonce is the caller's draw)."""
    return f"{name}: " + wrap_untrusted(text, nonce=nonce, store="chat", ref="project:member", label=name)
