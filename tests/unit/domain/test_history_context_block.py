"""The text one `*_context` key adds to full_text: the drive's key as history lines, every other as compact JSON,
nothing for a non-context key or an empty value. Invented items only."""
import pytest

from src.domain.history_context_block import context_missing_from, history_context_block

LINE_ENTRY = {"path": "Home/Lisbon lease.pdf", "ref": "drive:def456", "op": "opened"}


def test_the_drive_key_renders_lines():
    assert history_context_block("drive_context", [[LINE_ENTRY, LINE_ENTRY]]) == (
        "[Drive: Home/Lisbon lease.pdf ref=drive:def456 — opened whole]")


def test_other_context_keys_keep_their_compact_json():
    assert history_context_block("web_search_context", [{"query": "lab report units", "result": "mmol/L"}]) == (
        '{"web_search_context":[{"query":"lab report units","result":"mmol/L"}]}')


@pytest.mark.parametrize("key, value", [("drive_status", "ok"), ("drive_context", []), ("drive_context", None),
                                        ("drive_context", [[{}]]), ("web_search_context", {})])
def test_nothing_to_render_is_empty(key, value):
    assert history_context_block(key, value) == ""


WEB, FILES = "web_search_context", "email_file_context"
FELT = {"query": "shed roof", "result": 'Lay the "felt" in two layers.\nNail it down.'}
DOOR = {"query": "shed door", "result": "Oil the hinges."}
QUOTE = {"label": '[Email file: "quote.pdf" (12 KB, application/pdf) ref=email:m1/1]', "ref": "email:m1/1"}
PLAN = {"label": '[Email file: "plan.pdf" (9 KB, application/pdf) ref=email:m1/2]', "ref": "email:m1/2"}
DRIVE = [[{"path": "opened", "ref": "opened", "op": "opened"}]]
MAIL = [{"you_searched": "roof", "you_received": [{"id": "m1", "summary": "roof"}]}]


@pytest.mark.parametrize("key, value, activity, left", [
    (WEB, [FELT], f"Tool result: {FELT['result']}", []),
    (WEB, [FELT, DOOR], f"Tool result: [Primary specialist: Web Search]\n{FELT['result']}", [DOOR]),
    (WEB, [FELT], f"Tool result: {FELT['result'][:-5]}", [FELT]),                       # cut in the activity
    (WEB, [FELT], "", [FELT]),                                                          # a chat keeps no activity
    (WEB, [{"query": "shed roof", "result": ""}], "Tool result: none", [{"query": "shed roof", "result": ""}]),
    (FILES, [[QUOTE, PLAN], [QUOTE]], f"Tool result: Email m1:\n{QUOTE['label']}", [[PLAN]]),
    (FILES, [[QUOTE]], "Tool result: ref=email:m1/1", [[QUOTE]]),                       # the ref alone is not the label
    ("drive_context", DRIVE, "Tool result: opened", DRIVE),                             # a digest, never compared
    ("email_search_context", MAIL, "Tool result: m1 roof", MAIL),
])
def test_only_entries_the_tool_activity_holds_word_for_word_are_left_out(key, value, activity, left):
    assert context_missing_from(activity, key, value) == left
