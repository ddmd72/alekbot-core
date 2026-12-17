"""The inbox secretary's pure part (src/domain/inbox_secretary.py): identity notes against handed letters and letters
earlier in the session, the deadline check, the batch's names and path, the reading's shape, and the batch file, with
full numbers masked only in what a sender or the model chose.

Invented cast: Alex Doe (`usr-1`); the hardware shop Ferretería El Tornillo Feliz, invoice FA-0137, 249,00 EUR; the
statement of the account ending 4821; Café Andorinha. Times: Europe/Berlin."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.document_limits import presentation_cap
from src.domain.document_read import ReadStatus
from src.domain.inbox_secretary import (
    ATTACHMENT_TEXT_MAX,
    BATCH_NAME_TRIES,
    LETTER_MARGIN,
    EnvelopeAttachment,
    Letter,
    LetterNotes,
    LetterPart,
    LetterReading,
    ReadingStatus,
    RecordedLetter,
    Sameness,
    attachment_label,
    batch_names,
    batch_path,
    box_folder,
    identity_notes,
    letter_of,
    may_start_letter,
    render_batch,
    unread_reason,
)
from src.domain.inbox_secretary import read_note, unread_code, unread_text
from src.domain.owner_inbox import RUN_LOCK_FOR, received_item
from src.domain.workspace import is_outside_content
from tests.support.clock_instants import BERLIN

UTC = timezone.utc
MORNING = datetime(2026, 10, 2, 6, 14, tzinfo=UTC)          # 08:14 in Berlin (summer time)
EVENING = datetime(2026, 10, 2, 17, 40, tzinfo=UTC)         # 19:40 in Berlin


def _luhn_complete(body: str) -> str:
    """`body` with the Luhn check digit appended."""
    for check in "0123456789":
        digits = body + check
        total = sum((v - 9 if v > 9 else v) for v in (int(c) * (2 if i % 2 else 1) for i, c in enumerate(reversed(digits))))
        if total % 10 == 0:
            return digits
    raise AssertionError("unreachable")


DIGITS = _luhn_complete("4" + "0" * 3 + "1111" + "2222" + "333")    # a card number assembled at runtime (prefix 4, Luhn)
CARD = " ".join(DIGITS[i:i + 4] for i in range(0, 16, 4))
MASKED = "•••• •••• •••• " + DIGITS[-4:]
STATEMENT, RECEIPT, TRANSFER = "b81c55e09a7d3f12" * 4, "3f9a0c2d81b7e645" * 4, "9e0d41c7a2b85f36" * 4
REF = "owner-inbox/usr-1/money_transaction/{item}/{n}-{h}.{ext}"


def _attachment(n: int, item: str, sha: str, name: str, kind: str = "pdf") -> EnvelopeAttachment:
    ext = {"pdf": "pdf", "jpeg": "jpg", "png": "png"}[kind]
    return EnvelopeAttachment(number=n, path=REF.format(item=item, n=n, h=sha[:16], ext=ext), kind=kind, name=name,
                              sha256=sha)


FIRST = Letter(item_id="7c41e09a" + "0" * 24, label="7c41e09a", received_at=MORNING, client_name="test-client",
               text="Fwd: September statement and the receipt for the new lock",
               attachments=(_attachment(1, "i1", RECEIPT, "IMG_0412.jpg", "jpeg"),
                            _attachment(2, "i1", STATEMENT, "statement-2026-09.pdf")),
               batch="2026-10-03-0700")
SECOND = Letter(item_id="d2e85b17" + "0" * 24, label="d2e85b17", received_at=EVENING, client_name="test-client",
                text="statement for the tax return",
                attachments=(_attachment(1, "i2", STATEMENT, "statement-2026-09.pdf"),
                             _attachment(2, "i2", TRANSFER, "transfer-confirmation.png", "png")))


class TestIdentityNotes:
    def test_an_attachment_equal_to_an_earlier_letters_names_that_attachment_and_its_batch(self):
        notes = identity_notes(SECOND, [FIRST])
        assert notes.attachments == {1: Sameness("7c41e09a", MORNING, "2026-10-03-0700", 2)}
        assert notes.text is None                                    # another text: no note

    def test_nothing_matches_with_nothing_earlier_or_against_the_letter_itself(self):
        assert identity_notes(SECOND, []) == LetterNotes()
        assert identity_notes(FIRST, [FIRST]) == LetterNotes()

    def test_the_first_earlier_letter_in_order_is_named(self):
        resend = Letter(item_id="a" * 32, label="aaaaaaaa", received_at=EVENING + timedelta(hours=1),
                        client_name="test-client", text="", attachments=(_attachment(1, "i3", STATEMENT, "s.pdf"),))
        assert identity_notes(resend, [FIRST, SECOND]).attachments[1].label == "7c41e09a"

    def test_an_equal_non_blank_text_gets_a_note_and_a_blank_one_never(self):
        same_text = Letter(item_id="b" * 32, label="bbbbbbbb", received_at=EVENING, client_name="",
                           text="  statement for the tax return\n")
        assert identity_notes(same_text, [SECOND]).text == Sameness("d2e85b17", EVENING, "")
        blank = Letter(item_id="c" * 32, label="cccccccc", received_at=EVENING, client_name="", text=" ")
        assert identity_notes(blank, [Letter(**{**blank.__dict__, "item_id": "d" * 32})]).text is None


def test_a_letter_starts_only_while_the_run_lock_covers_its_call_and_the_margin():
    call = timedelta(minutes=10)
    edge = RUN_LOCK_FOR - call - LETTER_MARGIN
    assert may_start_letter(edge - timedelta(seconds=1), call, RUN_LOCK_FOR)
    assert not may_start_letter(edge, call, RUN_LOCK_FOR)


def test_the_batch_names_are_the_start_minute_then_the_next_ones_and_the_folder_is_the_boxs():
    names = batch_names(datetime(2026, 10, 3, 7, 0))
    assert names[:2] == ["2026-10-03-0700", "2026-10-03-0701"] and len(names) == BATCH_NAME_TRIES
    assert batch_path("money_transaction", names[0]) == "references/inbox/money_transaction/2026-10-03-0700.md"
    assert is_outside_content(batch_path("money_transaction", names[0]))
    assert box_folder("money_transaction") == "references/inbox/money_transaction/"


@pytest.mark.parametrize("build", [
    lambda: LetterReading(ReadingStatus.OK),                                     # OK with no Markdown
    lambda: LetterReading(ReadingStatus.OK, markdown="x", reason="y"),
    lambda: LetterReading(ReadingStatus.REFUSED),                                # not OK with no reason
    lambda: LetterReading(ReadingStatus.REFUSED, reason="x", cut=True),
    lambda: LetterPart(),
    lambda: LetterPart(text="x", path="/tmp/a.pdf", mime="application/pdf"),
    lambda: LetterPart(path="/tmp/a.pdf"),
    lambda: RecordedLetter(FIRST, LetterNotes(), LetterReading.unavailable("down")),
])
def test_inconsistent_values_are_refused(build):
    with pytest.raises(ValueError):
        build()


def test_a_letter_is_read_from_its_items_payload_with_its_batch():
    item = received_item(user_id="usr-1", account_id="acc-1", type_id="money_transaction", source_id="s1",
                         body_hash="h", occurred_at=MORNING, now=MORNING, payload={
                             "text": "invoice FA-0137", "client_name": "test-client",
                             "attachments": [{"path": FIRST.attachments[0].path, "kind": "jpeg",
                                              "name": "IMG_0412.jpg", "sha256": RECEIPT, "size": 3}, "junk"]})
    letter = letter_of(item)
    assert (letter.label, letter.text, letter.client_name, letter.batch) == (item.label, "invoice FA-0137",
                                                                            "test-client", "")
    assert letter.attachments == (FIRST.attachments[0],)


class TestBatch:
    def _batch(self, *letters: RecordedLetter) -> str:
        return render_batch(title="Money transactions", name="2026-10-03-0700",
                            started_at=datetime(2026, 10, 3, 5, 0, tzinfo=UTC),
                            delete_after=datetime(2026, 12, 2, 5, 0, tzinfo=UTC), zone=BERLIN, letters=letters)

    def test_the_head_and_each_letters_code_written_lines(self):
        second = RecordedLetter(SECOND, identity_notes(SECOND, [FIRST]),
                                LetterReading.refused("declined by the model"), unread={2: "the original is gone"})
        text = self._batch(RecordedLetter(FIRST, LetterNotes(), LetterReading.ok("**1 · Receipt.** FA-0137")), second)
        assert text.startswith("# Money transactions · batch 2026-10-03-0700\nWritten by the inbox secretary, session "
                               "started 2026-10-03 07:00 (owner's time) · 2 letters, oldest first · deleted after "
                               "2026-12-02\n")
        assert "## Letter 7c41e09a · received 2026-10-02 08:14\nFrom: test-client\n" in text
        assert (f"1. statement-2026-09.pdf · PDF · ref {SECOND.attachments[0].path} · opens until 2026-11-01\n"
                "   Identical to attachment 2 of letter 7c41e09a received 2026-10-02 08:14 (batch 2026-10-03-0700).")\
            in text
        assert "   Not read: the original is gone" in text
        assert text.rstrip().endswith("Letter not read: declined by the model.")
        assert text.index("7c41e09a · received") < text.index("d2e85b17 · received")

    def test_a_cut_record_says_so_and_a_session_letter_is_named_in_this_batch(self):
        resend = Letter(item_id="e" * 32, label="eeeeeeee", received_at=EVENING, client_name="test-client",
                        text=FIRST.text)
        first = Letter(**{**FIRST.__dict__, "batch": ""})
        text = self._batch(RecordedLetter(resend, identity_notes(resend, [first]),
                                          LetterReading.ok("rows", cut=True)))
        assert "The letter's text is identical to the text of letter 7c41e09a received 2026-10-02 08:14 (batch " \
               "2026-10-03-0700)." in text
        assert text.rstrip().endswith("rows\n\nRecord cut at the length limit; open the original.")

    def test_full_numbers_are_masked_in_the_models_text_and_the_senders_names_only(self):
        named = Letter(item_id="f" * 32, label="ffffffff", received_at=MORNING, client_name=f"card {CARD}",
                       text="", attachments=(EnvelopeAttachment(1, REF.format(item="i9", n=1, h=DIGITS,
                                                                              ext="pdf"),
                                                                "pdf", f"{CARD}.pdf", "ff"),))
        text = self._batch(RecordedLetter(named, LetterNotes(), LetterReading.ok(f"Paid with {CARD}, Café Andorinha")))
        assert CARD not in text and text.count(MASKED) == 3   # the name, the file name, the model's text
        assert f"ref owner-inbox/usr-1/money_transaction/i9/1-{DIGITS}.pdf" in text     # code's ref untouched
        assert "Café Andorinha" in text


    def test_a_cut_attachment_text_gets_its_code_line(self):
        text = self._batch(RecordedLetter(SECOND, LetterNotes(), LetterReading.ok("rows"), cut=frozenset({1})))
        assert (f"opens until 2026-11-01\n   Text cut at {ATTACHMENT_TEXT_MAX:,} characters; the rest is not in this "
                "record — open the original.") in text


def test_the_secretarys_cut_is_the_delivered_stores_presentation_cap():
    assert ATTACHMENT_TEXT_MAX == presentation_cap("delivered")     # present_text then never cuts with its chat note


def test_every_unread_status_has_a_short_reason_of_the_secretarys_own():
    reasons = {status: unread_reason(status) for status in ReadStatus}
    assert reasons[ReadStatus.TOO_LARGE] == "the file is above the size limit"
    assert reasons[ReadStatus.TIMEOUT] == "it could not be read in time"
    assert unread_reason(None) == reasons[ReadStatus.ERROR] == "the file could not be converted to text"
    for reason in reasons.values():
        assert reason and "user" not in reason and "try again" not in reason and "Tool note" not in reason


def test_an_attachment_label_carries_its_number_and_its_masked_name():
    assert attachment_label(2, "statement-2026-09.pdf") == "Attachment 2: statement-2026-09.pdf"
    assert attachment_label(1, f"{CARD}.pdf") == f"Attachment 1: {MASKED}.pdf"
    assert attachment_label(3, "") == "Attachment 3: attachment"


@pytest.mark.parametrize(("reading", "unread", "nothing", "note"), [
    (LetterReading.ok("rows"), {}, False, None),
    (LetterReading.ok("rows"), {3: "encrypted", 2: "gone"}, False, "gone"),         # the first unread by number
    (LetterReading.refused("declined by the model"), {2: "gone"}, False, "letter_refused"),   # the letter's own first
    (LetterReading.refused("nothing in it could be read"), {1: "not_owned"}, True, "nothing_readable"),
])
def test_a_recorded_letters_read_note_is_its_own_code_else_its_first_unread_attachments(reading, unread, nothing, note):
    assert read_note(reading, unread, nothing_readable=nothing) == note


def test_each_unread_code_names_the_batch_reason_of_its_cause():
    for status in ReadStatus:
        assert unread_text(unread_code(status)) == unread_reason(status)
    assert (unread_code(ReadStatus.ENCRYPTED), unread_code(ReadStatus.ERROR), unread_code(None)) == \
        ("encrypted", "conversion", "conversion")
    assert (unread_text("gone"), unread_text("not_owned")) == ("the file is no longer stored",
                                                               "the file does not belong to this owner")
