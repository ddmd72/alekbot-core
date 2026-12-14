"""Another voice in a channel bound to an agent, as the channel's history sends it to the model.

A bound channel answers every whitelisted member under that member's own identity, so its history holds words that are
not the current sender's: another member's message, and a message of a bot that is not ours. Both are outside content.
Another member reads exactly as a member of a project channel does (`project_member_turn.member_prompt_text`: the
author's label outside the wrapper, the text inside it), so both surfaces look the same to a model. A foreign bot has
the same shape under its own ref. Our own bot and the current sender stay plain turns and never come through here.
"""
from .project_member_turn import cap_member_text, member_prompt_text
from .untrusted_text import wrap_untrusted

_LABEL_MAX = 80
FALLBACK_MEMBER_LABEL = "Member"
FALLBACK_BOT_LABEL = "Bot"


def plain_label(label: str, fallback: str) -> str:
    """A platform display name (the person's own text) for a label: one line, no markup characters, capped."""
    cleaned = "".join(" " if (ord(c) < 32 or ord(c) == 127 or c in "`<>") else c for c in label).strip()
    return " ".join(cleaned.split())[:_LABEL_MAX] or fallback


def other_member_text(name: str, text: str, nonce: str) -> str:
    """Another human's message: `name: ` and the capped text inside the chat wrapper, the project member's bytes."""
    return member_prompt_text(plain_label(name, FALLBACK_MEMBER_LABEL), cap_member_text(text), nonce)


def foreign_bot_text(name: str, text: str, nonce: str) -> str:
    """A message of a bot that is not ours: the same shape, ref `channel:bot`; never a model turn."""
    label = plain_label(name, FALLBACK_BOT_LABEL)
    return f"{label}: " + wrap_untrusted(cap_member_text(text), nonce=nonce, store="chat", ref="channel:bot",
                                         label=label)
