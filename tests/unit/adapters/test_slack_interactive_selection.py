"""The `$inbox` picker on Slack (VOICE_NOTES_RFC §9.7): checkboxes in a block whose id has no colon (a toggle is not a
choice), an OK button whose block id is the binding. Mocked at the slack_sdk client boundary only."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.slack.binding_codec import decode
from src.adapters.slack.interactive_message_adapter import SlackInteractiveMessageAdapter
from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_selection import MAX_ROWS, InteractiveSelection, SelectionRow
from src.domain.messaging import MessageRef


def selection(count: int = 2) -> InteractiveSelection:
    return InteractiveSelection(
        prompt="What should I process now?",
        rows=tuple(SelectionRow(id=f"type_{n}", label=f"Kind {n} ({n})") for n in range(1, count + 1)),
        confirm_label="OK", binding=InteractiveBinding(kind="owner_inbox_pick", id="p1"), reply_hint="Reply 1 3",
        all_word="all")


def client():
    c = MagicMock()
    c.chat_postMessage = AsyncMock(return_value={"ok": True, "channel": "D0OWNER", "ts": "1760.01"})
    c.chat_update = AsyncMock(return_value={"ok": True})
    return c


async def test_post_selection_builds_checkboxes_without_a_colon_in_their_block_id_and_an_ok_button_with_the_binding():
    c = client()
    ref = await SlackInteractiveMessageAdapter(c).post_selection("slack", "D0OWNER", selection())
    assert ref == MessageRef("slack", "D0OWNER", "1760.01")
    blocks = c.chat_postMessage.await_args.kwargs["blocks"]
    rows = next(b for b in blocks if b.get("accessory", {}).get("type") == "checkboxes")
    assert decode(rows["block_id"]) is None
    assert [o["value"] for o in rows["accessory"]["options"]] == ["type_1", "type_2"]
    assert rows["accessory"]["options"][0]["text"] == {"type": "plain_text", "text": "Kind 1 (1)", "emoji": False}
    [actions] = [b for b in blocks if b["type"] == "actions"]
    assert decode(actions["block_id"]) == InteractiveBinding(kind="owner_inbox_pick", id="p1")
    [ok] = actions["elements"]
    assert (ok["action_id"], ok["text"]["text"]) == ("ok", "OK")


async def test_ten_rows_are_ten_options():
    c = client()
    await SlackInteractiveMessageAdapter(c).post_selection("slack", "D0OWNER", selection(MAX_ROWS))
    rows = next(b for b in c.chat_postMessage.await_args.kwargs["blocks"] if "accessory" in b)
    assert len(rows["accessory"]["options"]) == 10


async def test_show_selection_without_controls_keeps_the_prompt_and_the_note_only():
    c = client()
    await SlackInteractiveMessageAdapter(c).show_selection(MessageRef("slack", "D0OWNER", "1760.01"), selection(),
                                                           "Processing: Kind 1…", False)
    kwargs = c.chat_update.await_args.kwargs
    assert (kwargs["channel"], kwargs["ts"]) == ("D0OWNER", "1760.01")
    assert [b["type"] for b in kwargs["blocks"]] == ["section", "context"]
    assert "accessory" not in kwargs["blocks"][0]
    assert kwargs["blocks"][1]["elements"][0]["text"] == "Processing: Kind 1…"
    assert "Processing: Kind 1…" in kwargs["text"]


async def test_show_selection_with_kept_controls_puts_the_checkboxes_and_ok_back():
    c = client()
    await SlackInteractiveMessageAdapter(c).show_selection(MessageRef("slack", "D0OWNER", "1760.01"), selection(),
                                                           "Pick at least one kind.", True)
    blocks = c.chat_update.await_args.kwargs["blocks"]
    assert [b["type"] for b in blocks] == ["section", "context", "actions"]
    assert blocks[0]["accessory"]["type"] == "checkboxes"
    assert decode(blocks[2]["block_id"]).kind == "owner_inbox_pick"


async def test_a_slack_error_is_raised_and_a_foreign_platform_refused():
    c = client()
    c.chat_postMessage.side_effect = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        await SlackInteractiveMessageAdapter(c).post_selection("slack", "D0OWNER", selection())
    with pytest.raises(ValueError):
        await SlackInteractiveMessageAdapter(client()).post_selection("telegram", "1", selection())
