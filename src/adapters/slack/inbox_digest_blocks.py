"""The owner inbox digest as Slack blocks (VOICE_NOTES_RFC §9.6): a header, per entry ONE section with its numbered heading
and render lines and then ONE actions block (a button per chat option, the item and its revision as the block id) or, once
the entry was decided or replaced, ONE context block with its outcome; then the summary lines, the more line and the reply
hint as context blocks.

An entry's text is a `plain_text` section: everything in it is shown literally (a transcript's `*bold*`, `_x_` or `<@U1>`
is never formatted or obeyed). Slack's limits are applied here: a section's text at most `MAX_TEXT_CHARS`, a button's at
most `MAX_BUTTON_TEXT_CHARS`, a message at most 50 blocks (a digest of 10 entries and 5 summary lines is 28).
"""
from typing import Any, Dict, List

from ...domain.owner_inbox_digest import InboxDigest, item_binding
from .binding_codec import encode
from .interactive_message_adapter import ELLIPSIS, MAX_BUTTON_TEXT_CHARS, MAX_TEXT_CHARS
from .mrkdwn_text import escape_literal

# The fallback text of the message (notifications, clients without blocks): what the plain-text layout fits to.
FALLBACK_CHARS = 3000


def _capped(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    return text if len(text) <= limit else text[: limit - len(ELLIPSIS)].rstrip() + ELLIPSIS


def _plain_section(text: str) -> Dict[str, Any]:
    return {"type": "section", "text": {"type": "plain_text", "text": _capped(text), "emoji": False}}


def _context(text: str, plain: bool = False) -> Dict[str, Any]:
    element = ({"type": "plain_text", "text": _capped(text), "emoji": False} if plain
               else {"type": "mrkdwn", "text": _capped(escape_literal(text))})
    return {"type": "context", "elements": [element]}


def digest_blocks(digest: InboxDigest) -> List[Dict[str, Any]]:
    digest = digest.with_cut(digest.cut_numbers("slack"))       # an entry cut by a section keeps no accepting button
    blocks: List[Dict[str, Any]] = [_plain_section(digest.header)]
    for entry in digest.entries:
        blocks.append(_plain_section("\n".join([entry.heading(), *entry.lines])))
        if entry.outcome:
            blocks.append(_context(entry.outcome, plain=True))
            continue
        buttons = [
            {"type": "button", "action_id": option.name, "value": option.name,
             "text": {"type": "plain_text", "text": _capped(option.label, MAX_BUTTON_TEXT_CHARS), "emoji": False}}
            for option in entry.options
        ]
        if buttons:
            blocks.append({"type": "actions", "block_id": encode(item_binding(entry.item_id, entry.revision)),
                           "elements": buttons})
    for line in digest.summary_lines:
        blocks.append(_context(line))
    if digest.more_line:
        blocks.append(_context(digest.more_line))
    if digest.reply_hint:
        blocks.append(_context(digest.reply_hint))
    return blocks


def digest_fallback(digest: InboxDigest) -> str:
    digest = digest.with_cut(digest.cut_numbers("slack"))
    return digest.plain_text(FALLBACK_CHARS)
