"""The shared erase-request renderer and the history lines (DRIVE_FILE_NOTES_RFC §4.8, §4.9; core contract §6): the erase
request with the command alone, the partial-erase counts, and the history events. The note receipt renderer is gone
(decisions/chat_carries_conversation_only.md)."""
import pytest

from src.domain.drive_note import (
    DRIVE_NOTE_ERASE_DELIVERY, DRIVE_NOTE_RECEIPT_DELIVERY, ERASE_SCOPE_ALL, ERASE_SCOPE_ONE, STATUS_SOON,
    EraseRequestReceipt, NoteReceipt,
)
from src.domain.drive_note_receipt import (
    drive_note_call_event, render_drive_note_erase, render_drive_note_erased,
)
from src.locales import en, es, fr, uk

TEXT = "the contractor's invoice {for} the bathroom repair — «ремонт ванної» 1.048,45 €"


def strings(module=en):
    return lambda message: module.UI_STRINGS[message.value]


def receipt(**kw) -> dict:
    base = dict(action="set", note_id="n1", ref="drive:abc", path="Docs/invoice.pdf", version=3, text=TEXT,
                doc_type="bank_statement", life_areas=("home", "legal_admin"), status=STATUS_SOON)
    base.update(kw)
    return NoteReceipt(**base).delivery_data()


def test_the_erase_request_is_the_line_and_the_command_alone():
    one = EraseRequestReceipt(scope=ERASE_SCOPE_ONE, code="a1b2c3", note_count=1, path="Docs/invoice.pdf",
                              version_count=4).delivery_data()
    line, command = render_drive_note_erase(one, strings())
    assert "Docs/invoice.pdf" in line and "versions: 4" in line and "10 minutes" in line and "a1b2c3" not in line
    assert command == "`$drive-notes erase a1b2c3`"
    every = EraseRequestReceipt(scope=ERASE_SCOPE_ALL, code="ffee01", note_count=7).delivery_data()
    line, command = render_drive_note_erase(every, strings())
    assert "notes: 7" in line and command == "`$drive-notes erase-all ffee01`"


def test_the_erase_reply_names_the_counts_left():
    assert render_drive_note_erased(3, 0, strings()) == "🗑️ Notes erased for good, with their history: 3."
    partial = render_drive_note_erased(2, 1, strings())
    # final review C-I3: the one-note case in the singular; an erase-all's partial names the command
    assert partial == "🗑️ Notes erased for good: 2. Not erased right now: 1; ask me to erase it again."
    assert render_drive_note_erased(2, 1, strings(), "all") == (
        "🗑️ Notes erased for good: 2. Not erased right now: 1; send `$drive-notes erase-all` again to erase them.")


@pytest.mark.parametrize("module", [uk, en, fr, es], ids=["uk", "en", "fr", "es"])
def test_the_erase_counts_read_right_for_one_note(module):
    one = render_drive_note_erased(1, 0, strings(module))
    assert one.rstrip(".").endswith(": 1")                  # "<label>: {count}", never "1 notes"
    partial = render_drive_note_erased(1, 1, strings(module))
    assert ": 1" in partial and "{" not in partial


def test_the_call_event_carries_the_ref_and_never_the_text_or_the_code():
    event = drive_note_call_event(DRIVE_NOTE_RECEIPT_DELIVERY, receipt())
    assert event == "[System: drive note saved during a call with Lelik: Docs/invoice.pdf ref=drive:abc v3]"
    assert TEXT not in event
    erase = EraseRequestReceipt(scope=ERASE_SCOPE_ONE, code="a1b2c3", note_count=1, path="Docs/x.pdf",
                                version_count=2).delivery_data()
    erase_event = drive_note_call_event(DRIVE_NOTE_ERASE_DELIVERY, erase)
    assert "Docs/x.pdf" in erase_event and "a1b2c3" not in erase_event
