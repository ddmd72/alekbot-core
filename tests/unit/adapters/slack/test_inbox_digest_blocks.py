"""The owner inbox digest as Slack blocks (VOICE_NOTES_RFC §9.6)."""
from src.adapters.slack.binding_codec import decode
from src.adapters.slack.inbox_digest_blocks import digest_blocks, digest_fallback
from src.domain.owner_inbox_digest import InboxDigest
from tests.support.owner_inbox_digest_samples import digest, entry

MAX_BLOCKS = 50


def test_ten_entries_and_five_summary_lines_fit_a_message():
    blocks = digest_blocks(digest(count=10, summary=5))
    assert len(blocks) == 28 <= MAX_BLOCKS


def test_each_open_entry_has_one_section_and_one_actions_block_bound_to_its_item_and_revision():
    blocks = digest_blocks(digest(count=2))
    actions = [b for b in blocks if b["type"] == "actions"]
    assert [decode(b["block_id"]).kind for b in actions] == ["owner_inbox", "owner_inbox"]
    assert [decode(b["block_id"]).id for b in actions] == ["item1.1", "item2.1"]
    for block in actions:
        assert [e["action_id"] for e in block["elements"]] == ["accept", "defer"]
        assert [e["value"] for e in block["elements"]] == ["accept", "defer"]
        assert [e["text"]["text"] for e in block["elements"]] == ["Accept", "To Cabinet"]


def test_an_entry_text_is_plain_and_literal():
    nasty = ("*bold* and _it_ <@U1> <!channel> &amp;",)
    blocks = digest_blocks(digest(count=1, entries=(entry(1, lines=nasty),)))
    section = blocks[1]
    assert section["type"] == "section" and section["text"]["type"] == "plain_text"
    assert section["text"]["text"] == "1 · Voice notes · 08:30\n*bold* and _it_ <@U1> <!channel> &amp;"
    assert section["text"]["emoji"] is False


def test_a_long_entry_is_capped_at_3000_characters_with_an_ellipsis():
    blocks = digest_blocks(digest(count=1, entries=(entry(1, lines=("z" * 5000,)),)))
    text = blocks[1]["text"]["text"]
    assert len(text) == 3000 and text.endswith("…")


def test_a_decided_entry_has_a_context_block_with_its_outcome_and_no_actions():
    blocks = digest_blocks(digest(count=2, entries=(entry(1, outcome="✓ Accepted"), entry(2))))
    assert [b["type"] for b in blocks[:5]] == ["section", "section", "context", "section", "actions"]
    assert blocks[2]["elements"][0]["text"] == "✓ Accepted"
    assert [b["type"] for b in blocks].count("actions") == 1


def test_summary_more_and_hint_are_context_blocks_after_the_entries_with_markup_escaped():
    shown = digest(count=1, summary=1, more_line="and 3 more <b> in the Cabinet", reply_hint="Reply 1")
    blocks = digest_blocks(shown)
    tail = [b["elements"][0]["text"] for b in blocks[-3:]]
    assert tail == ["1 new — Kind 1: review in the Cabinet https://cab", "and 3 more &lt;b&gt; in the Cabinet", "Reply 1"]
    assert all(b["type"] == "context" for b in blocks[-3:])


def test_the_fallback_is_the_plain_text_layout_within_3000_characters():
    long = digest(count=1, entries=(entry(1, lines=("z" * 5000,)),))
    fallback = digest_fallback(long)
    assert len(fallback) <= 3000
    assert fallback == long.with_cut(long.cut_numbers("slack")).plain_text(3000)
    assert InboxDigest.from_data(long.to_data()) == long


def test_an_entry_cut_by_a_section_offers_only_the_cabinet_button():
    blocks = digest_blocks(digest(count=2, entries=(entry(1), entry(2, lines=("z" * 5000,)))))
    actions = [b for b in blocks if b["type"] == "actions"]
    assert [[e["action_id"] for e in b["elements"]] for b in actions] == [["accept", "defer"], ["defer"]]
