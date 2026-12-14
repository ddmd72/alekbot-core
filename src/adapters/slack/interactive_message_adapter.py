"""SlackInteractiveMessageAdapter — an interactive message as Slack blocks: the prompt, the quoted subject, one button
per option. Builds from the `InteractiveMessage` alone and knows nothing about what is asked. Slack's escaping and
limits are applied here; a Slack error is raised, and the caller decides what it means."""
from typing import Any, Dict, List

from ...domain.choice_outcome import ChoiceOutcome
from ...domain.interactive_message import InteractiveMessage
from ...domain.interactive_selection import InteractiveSelection
from ...domain.messaging import MessageRef
from ...ports.interactive_message_port import InteractiveMessagePort
from ...utils.logger import logger
from .binding_codec import encode
from .mrkdwn_text import escaped_pieces

PLATFORM = "slack"
# Slack's limit for the text of a section block (and of the other text objects we use).
MAX_TEXT_CHARS = 3000
# Slack's limit for the text of a button; a domain option label is at most this long (pinned by a test).
MAX_BUTTON_TEXT_CHARS = 75
ELLIPSIS = "…"


def _capped(pieces: List[str], limit: int = MAX_TEXT_CHARS) -> str:
    """The pieces joined, cut at `limit` with an ellipsis. A piece is never cut in half (an escape such as `&amp;` must
    stay whole)."""
    total = 0
    kept: List[str] = []
    for piece in pieces:
        if total + len(piece) > limit:
            while kept and total + len(ELLIPSIS) > limit:
                total -= len(kept.pop())
            return "".join(kept) + ELLIPSIS
        kept.append(piece)
        total += len(piece)
    return "".join(kept)


def _mrkdwn(text: str) -> str:
    """`text` as Slack `mrkdwn`: `&`, `<` and `>` escaped (so `<!channel>` or `<@U1>` is shown, not obeyed), then capped."""
    return _capped(escaped_pieces(text))


def _quote_mrkdwn(quote: str) -> str:
    """The quote as a Slack block quote: every line starts with `> `, after the text has been escaped."""
    pieces = ["> "]
    for ch, piece in zip(quote, escaped_pieces(quote)):
        pieces.append("\n> " if ch == "\n" else piece)
    return _capped(pieces)


def _plain(text: str) -> str:
    return text if len(text) <= MAX_TEXT_CHARS else text[: MAX_TEXT_CHARS - len(ELLIPSIS)] + ELLIPSIS


def _section(text: str) -> Dict[str, Any]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _subject_blocks(message: InteractiveMessage) -> List[Dict[str, Any]]:
    blocks = [_section(_mrkdwn(message.prompt.strip()))]
    if message.quote.strip():
        blocks.append(_section(_quote_mrkdwn(message.quote.strip())))
    return blocks


def _fallback_text(message: InteractiveMessage) -> str:
    """What a notification or a client without blocks shows: the prompt, the quoted subject, the numbered options and the
    reply hint. A long quote is cut to fit `MAX_TEXT_CHARS` so that the options and the hint always stay."""
    options = message.options_line()
    head = _mrkdwn(message.prompt.strip())
    tail = _mrkdwn("\n".join([options, message.reply_hint.strip()] if message.reply_hint.strip() else [options]))
    quote = message.quote.strip()
    if not quote:
        return f"{head}\n{tail}"
    budget = MAX_TEXT_CHARS - len(head) - len(tail) - 2 - 2  # two newlines, two guillemets
    if budget <= len(ELLIPSIS):
        return f"{head}\n{tail}"
    shown = _capped(escaped_pieces(quote), budget)
    return f"{head}\n«{shown}»\n{tail}"


def _controls(message: InteractiveMessage) -> List[Dict[str, Any]]:
    """The reply hint and the actions block (one button per option, the binding as its `block_id`): what a posted message
    ends with, and what a refused pick leaves in place."""
    buttons = [
        {
            "type": "button",
            "action_id": option.id,
            "value": option.id,
            "text": {"type": "plain_text", "text": option.label, "emoji": False},
        }
        for _number, option in message.numbered_options()
    ]
    blocks: List[Dict[str, Any]] = []
    if message.reply_hint.strip():
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": _mrkdwn(message.reply_hint.strip())}]})
    blocks.append({"type": "actions", "block_id": encode(message.binding), "elements": buttons})
    return blocks


# The block id of a picker's checkboxes: NO colon, so the interactivity route reads a toggle as a block that is not one of
# its bindings and ignores it (only the OK button's block id, the binding, queues a choice).
SELECTION_ROWS_BLOCK_ID = "owner_inbox_rows"
SELECTION_ROWS_ACTION_ID = "rows"
SELECTION_OK_ACTION_ID = "ok"


def _selection_blocks(selection: InteractiveSelection, note: str, with_controls: bool) -> List[Dict[str, Any]]:
    """The picker: the prompt (a section whose accessory is the checkboxes, with controls) or the prompt alone, the note
    when there is one and, with controls, the OK button and the plain-text hint."""
    prompt = {"type": "mrkdwn", "text": _mrkdwn(selection.prompt.strip())}
    blocks: List[Dict[str, Any]] = [{"type": "section", "text": prompt}]
    if with_controls:
        blocks[0]["block_id"] = SELECTION_ROWS_BLOCK_ID
        blocks[0]["accessory"] = {
            "type": "checkboxes", "action_id": SELECTION_ROWS_ACTION_ID,
            "options": [{"text": {"type": "plain_text", "text": _plain(row.label)[:MAX_BUTTON_TEXT_CHARS], "emoji": False},
                         "value": row.id} for row in selection.rows],
        }
    if note.strip():
        blocks.append({"type": "context", "elements": [{"type": "plain_text", "text": _plain(note.strip()), "emoji": False}]})
    if with_controls:
        blocks.append({"type": "actions", "block_id": encode(selection.binding), "elements": [{
            "type": "button", "action_id": SELECTION_OK_ACTION_ID, "value": SELECTION_OK_ACTION_ID,
            "text": {"type": "plain_text", "text": selection.confirm_label, "emoji": False}}]})
    return blocks


class SlackInteractiveMessageAdapter(InteractiveMessagePort):

    def __init__(self, client):
        """`client`: the Slack `AsyncWebClient` (`app.client`)."""
        self._client = client

    async def post(self, platform: str, channel_id: str, message: InteractiveMessage) -> MessageRef:
        return await self._post(platform, channel_id, message, {})

    async def post_reply(
        self, platform: str, channel_id: str, message: InteractiveMessage, to_message_id: str,
    ) -> MessageRef:
        """`post` in the thread of the message `to_message_id` (its `ts` is the thread parent)."""
        return await self._post(platform, channel_id, message, {"thread_ts": to_message_id})

    async def _post(
        self, platform: str, channel_id: str, message: InteractiveMessage, thread: Dict[str, str],
    ) -> MessageRef:
        if platform != PLATFORM:
            raise ValueError(f"the Slack adapter cannot post to platform {platform}")
        blocks = _subject_blocks(message)
        blocks.extend(_controls(message))
        try:
            response = await self._client.chat_postMessage(
                channel=channel_id, blocks=blocks, text=_fallback_text(message), **thread,
            )
            return MessageRef(platform=PLATFORM, channel_id=response["channel"], message_id=response["ts"])
        except Exception as exc:
            logger.error(
                f"[SlackInteractive] post failed channel={channel_id} "
                f"binding={message.binding.kind}:{message.binding.id}: {type(exc).__name__}"
            )
            raise

    async def show_choice(self, ref: MessageRef, outcome: ChoiceOutcome) -> None:
        """Replace the message with its prompt and quote and, in place of the buttons, the option chosen or the note. With
        `keep_options` the note goes under the quote and the hint and the same actions block follow, so the buttons stay."""
        if ref.platform != PLATFORM:
            raise ValueError(f"the Slack adapter cannot update a message on platform {ref.platform}")
        chosen = outcome.chosen_option
        shown = f"✓ {chosen.label}" if chosen is not None else outcome.note.strip()
        blocks = _subject_blocks(outcome.message)
        blocks.append({"type": "context", "elements": [{"type": "plain_text", "text": _plain(shown), "emoji": False}]})
        text = _mrkdwn(f"{outcome.message.prompt.strip()}\n{shown}")
        if outcome.keep_options:
            blocks.extend(_controls(outcome.message))
            text = _mrkdwn(shown) + "\n" + _fallback_text(outcome.message)
        try:
            await self._client.chat_update(channel=ref.channel_id, ts=ref.message_id, blocks=blocks, text=text)
        except Exception as exc:
            logger.error(
                f"[SlackInteractive] update failed channel={ref.channel_id} "
                f"binding={outcome.message.binding.kind}:{outcome.message.binding.id}: {type(exc).__name__}"
            )
            raise

    async def post_selection(self, platform: str, channel_id: str, selection: InteractiveSelection) -> MessageRef:
        """The picker as checkboxes and an OK button. A Slack error is raised."""
        if platform != PLATFORM:
            raise ValueError(f"the Slack adapter cannot post to platform {platform}")
        try:
            response = await self._client.chat_postMessage(
                channel=channel_id, blocks=_selection_blocks(selection, "", True), text=_mrkdwn(selection.prompt.strip()))
            return MessageRef(platform=PLATFORM, channel_id=response["channel"], message_id=response["ts"])
        except Exception as exc:
            logger.error(f"[SlackInteractive] selection post failed channel={channel_id} "
                         f"binding={selection.binding.kind}:{selection.binding.id}: {type(exc).__name__}")
            raise

    async def show_selection(
        self, ref: MessageRef, selection: InteractiveSelection, note: str, keep_controls: bool,
    ) -> None:
        """Replace the picker with its prompt and the note; with `keep_controls` the checkboxes and OK follow."""
        if ref.platform != PLATFORM:
            raise ValueError(f"the Slack adapter cannot update a message on platform {ref.platform}")
        try:
            await self._client.chat_update(
                channel=ref.channel_id, ts=ref.message_id, blocks=_selection_blocks(selection, note, keep_controls),
                text=_mrkdwn(f"{selection.prompt.strip()}\n{note.strip()}".strip()))
        except Exception as exc:
            logger.error(f"[SlackInteractive] selection update failed channel={ref.channel_id} "
                         f"binding={selection.binding.kind}:{selection.binding.id}: {type(exc).__name__}")
            raise
