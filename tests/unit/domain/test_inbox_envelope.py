"""The envelope (`domain/inbox_envelope.py`): what `read_envelope` makes of one envelope as sent, every refusal with its
reason, the limits, the box's accepted kinds told by content, the prohibited numbers in the text and in TEXT attachments
(never in a PDF), and what the item keeps (the key, the ref, the payload, the Cabinet's lines).

The envelopes carry the invented hardware shop's invoice `FA-0137` (Ferretería El Tornillo Feliz, 249,00 EUR,
15/09/2026), card `**** 0000`. File bytes are synthetic signatures; full numbers are built at run time
(`test_prohibited_content.py`).
"""
import base64

import pytest

from src.domain.attachment_kind import AttachmentKind
from src.domain.inbox_envelope import (
    ATTACHMENT_BYTES_MAX,
    ATTACHMENTS_MAX,
    NAME_MAX,
    TEXT_MAX_CHARS,
    EnvelopeRefused,
    attachment_key,
    attachment_ref,
    envelope_payload,
    read_envelope,
)
from src.domain.inbox_envelope import envelope_card
from src.domain.inbox_key import INBOX_KEY_CLIENT_ID, key_source_name
from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE
from src.domain.owner_inbox_cabinet_view import InboxCard, InboxCardFile, SenderKind
from src.domain.owner_inbox_intake import RefusalReason
from tests.unit.domain.test_prohibited_content import IBAN, VISA

ACCEPTED = MONEY_TRANSACTION_INTAKE.accepted
TEXT = "Ferretería El Tornillo Feliz, factura FA-0137, 15/09/2026, 249,00 EUR, card **** 0000"
CSV = b"date;shop;amount\n2026-09-15;Ferreteria El Tornillo Feliz;249,00\n"
PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(16)
GIF = b"GIF89a\x01\x00\x01\x00\x00\x00\x00"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def test_an_envelope_is_its_text_and_its_attachments_by_content_and_other_keys_are_ignored():
    envelope = read_envelope({"text": TEXT, "attachments": [{"name": "FA-0137.csv", "data": b64(CSV)},
                                                             {"name": "receipt.txt", "data": b64(PNG)}],
                              "source_id": "FA-0137", "amount": "249.00", "occurred_at": "2026-09-15"}, ACCEPTED)
    assert envelope.text == TEXT
    assert [(a.name, a.kind, a.data) for a in envelope.attachments] == [
        ("FA-0137.csv", AttachmentKind.TEXT, CSV), ("receipt.txt", AttachmentKind.PNG, PNG)]   # a PNG named .txt


def test_text_alone_or_attachments_alone_is_an_envelope_and_one_attachment_object_is_a_list_of_one():
    assert read_envelope({"text": TEXT}, ACCEPTED).attachments == ()
    assert read_envelope({"attachments": {"data": b64(PDF)}}, ACCEPTED).text == ""


def test_the_data_is_read_liberally_as_base64():
    wrapped = "\n".join(b64(PDF)[i:i + 8] for i in range(0, len(b64(PDF)), 8))
    url_safe = base64.urlsafe_b64encode(PDF).decode().rstrip("=")
    for data in (wrapped, url_safe, f"data:application/pdf;base64,{b64(PDF)}"):
        assert read_envelope({"attachments": [{"data": data}]}, ACCEPTED).attachments[0].data == PDF


def test_a_name_is_for_display_only_and_sanitized():
    sent = "../../etc/" + "\x00‮factura\n" + "x" * 300
    [attachment] = read_envelope({"attachments": [{"name": sent, "data": b64(PDF)}]}, ACCEPTED).attachments
    assert "/" not in attachment.name and "\x00" not in attachment.name and "‮" not in attachment.name
    assert "\n" not in attachment.name and len(attachment.name) == NAME_MAX
    [nameless] = read_envelope({"attachments": [{"name": 7, "data": b64(PDF)}]}, ACCEPTED).attachments
    assert nameless.name == ""


@pytest.mark.parametrize("raw,reason", [
    ("FA-0137 249,00 EUR", RefusalReason.NOT_AN_ENVELOPE),
    ({"text": ["FA-0137"]}, RefusalReason.NOT_AN_ENVELOPE),
    ({"text": TEXT, "attachments": "FA-0137.pdf"}, RefusalReason.NOT_AN_ENVELOPE),
    ({"attachments": ["FA-0137.pdf"]}, RefusalReason.NOT_AN_ENVELOPE),
    ({}, RefusalReason.EMPTY),
    ({"text": "   ", "attachments": []}, RefusalReason.EMPTY),
    ({"text": "x" * (TEXT_MAX_CHARS + 1)}, RefusalReason.TEXT_TOO_LONG),
    ({"attachments": [{"data": b64(PDF)}] * (ATTACHMENTS_MAX + 1)}, RefusalReason.TOO_MANY_ATTACHMENTS),
    ({"attachments": [{"data": b64(PDF + bytes(ATTACHMENT_BYTES_MAX))}]}, RefusalReason.ATTACHMENTS_TOO_LARGE),
    ({"attachments": [{"data": b64(PDF + bytes(ATTACHMENT_BYTES_MAX // 2))}] * 2},
     RefusalReason.ATTACHMENTS_TOO_LARGE),
    ({"attachments": [{"data": "not base64 at all!"}]}, RefusalReason.NOT_DECODABLE),
    ({"attachments": [{"data": ""}]}, RefusalReason.NOT_DECODABLE),
    ({"attachments": [{"name": "FA-0137.pdf"}]}, RefusalReason.NOT_DECODABLE),
    ({"attachments": [{"name": "FA-0137.gif", "data": b64(GIF)}]}, RefusalReason.KIND_NOT_ACCEPTED),
    ({"attachments": [{"name": "FA-0137.pdf", "data": b64(b"PK\x03\x04 a zip")}]}, RefusalReason.KIND_NOT_ACCEPTED),
])
def test_an_envelope_outside_its_form_or_limits_is_refused_whole_with_its_reason(raw, reason):
    with pytest.raises(EnvelopeRefused) as refused:
        read_envelope(raw, ACCEPTED)
    assert refused.value.reason is reason


def test_a_kind_the_box_does_not_accept_is_refused_by_content():
    with pytest.raises(EnvelopeRefused) as refused:
        read_envelope({"attachments": [{"name": "FA-0137.txt", "data": b64(PDF)}]}, (AttachmentKind.TEXT,))
    assert refused.value.reason is RefusalReason.KIND_NOT_ACCEPTED


def test_a_pdf_is_not_scanned_for_numbers():
    pdf = PDF + f"card {VISA}".encode()
    assert read_envelope({"attachments": [{"data": b64(pdf)}]}, ACCEPTED).attachments[0].kind is AttachmentKind.PDF


def test_the_body_hash_covers_the_text_and_the_attachments_bytes_never_the_names():
    one = read_envelope({"text": TEXT, "attachments": [{"name": "a.pdf", "data": b64(PDF)}]}, ACCEPTED)
    renamed = read_envelope({"text": TEXT, "attachments": [{"name": "b.pdf", "data": b64(PDF)}]}, ACCEPTED)
    other = read_envelope({"text": TEXT, "attachments": [{"name": "a.pdf", "data": b64(PDF + b"x")}]}, ACCEPTED)
    assert one.body_hash == renamed.body_hash != other.body_hash
    assert read_envelope({"text": TEXT + "."}, ACCEPTED).body_hash != read_envelope({"text": TEXT}, ACCEPTED).body_hash


def test_the_item_keeps_refs_never_bytes_and_the_cabinet_shows_the_first_lines_and_the_files():
    envelope = read_envelope({"text": "FA-0137\n\nFerretería El Tornillo Feliz\n249,00 EUR\nIVA incluido",
                              "attachments": [{"name": "FA-0137.pdf", "data": b64(PDF)}]}, ACCEPTED)
    [attachment] = envelope.attachments
    key = attachment_key("u1", "money_transaction", "item-1", 1, attachment)
    assert key == f"owner-inbox/u1/money_transaction/item-1/1-{attachment.sha256[:16]}.pdf"
    ref = attachment_ref(key, attachment)
    assert ref == {"path": key, "kind": "pdf", "size": len(PDF), "name": "FA-0137.pdf", "sha256": attachment.sha256}
    payload = envelope_payload(envelope, [ref], "cli-1", "Bank feed")
    assert payload == {"text": envelope.text, "attachments": [ref], "client_id": "cli-1", "client_name": "Bank feed"}
    assert envelope_card(payload) == InboxCard(
        title="FA-0137", text=("FA-0137", "Ferretería El Tornillo Feliz", "249,00 EUR", "…"),
        files=(InboxCardFile("FA-0137.pdf", "pdf", len(PDF)),), sender="Bank feed", sender_kind=SenderKind.APP)
    assert envelope_card({"text": "", "attachments": [{"kind": "png"}]}) == InboxCard(
        title="", files=(InboxCardFile("", "png", None),))


# ------------------------------------------------------------------------------------------------ masking (owner, 2026-12-15)


def test_a_full_number_in_the_text_is_masked_and_the_envelope_is_read_and_marked():
    from tests.unit.domain.test_prohibited_content import _masked_like
    envelope = read_envelope({"text": f"{TEXT}, paid from {VISA}"}, ACCEPTED)
    assert envelope.masked is True and envelope.text == f"{TEXT}, paid from {_masked_like(VISA)}"
    assert VISA not in envelope.text


def test_a_full_number_in_a_text_file_is_masked_and_the_file_is_the_masked_one():
    import hashlib
    from tests.unit.domain.test_prohibited_content import _masked_like
    csv = f"2026-09-15;Ferretería El Tornillo Feliz;{IBAN};249,00\n".encode("cp1252")
    envelope = read_envelope({"text": TEXT, "attachments": [{"name": "statement.csv", "data": b64(csv)},
                                                             {"name": "FA-0137.pdf", "data": b64(PDF)}]}, ACCEPTED)
    [statement, pdf] = envelope.attachments
    expected = f"2026-09-15;Ferretería El Tornillo Feliz;{_masked_like(IBAN)};249,00\n".encode("cp1252")
    assert envelope.masked is True and envelope.text == TEXT
    assert (statement.kind, statement.data, statement.sha256) == (
        AttachmentKind.TEXT, expected, hashlib.sha256(expected).hexdigest())
    assert pdf.data == PDF
    key = attachment_key("u1", "money_transaction", "item-1", 1, statement)
    assert attachment_ref(key, statement)["size"] == len(expected)


def test_an_envelope_without_a_full_number_is_not_marked():
    envelope = read_envelope({"text": TEXT, "attachments": [{"name": "FA-0137.csv", "data": b64(CSV)}]}, ACCEPTED)
    assert envelope.masked is False and envelope.text == TEXT and envelope.attachments[0].data == CSV


def test_a_full_number_in_a_pdf_is_neither_masked_nor_marked():
    pdf = PDF + f"card {VISA}".encode()
    envelope = read_envelope({"attachments": [{"data": b64(pdf)}]}, ACCEPTED)
    assert envelope.masked is False and envelope.attachments[0].data == pdf


# ------------------------------------------------------------------------------------------------ the Cabinet's card

def test_the_card_is_the_first_line_as_title_the_first_lines_the_files_and_the_app_that_sent_it():
    envelope = read_envelope({"text": "FA-0137\n\nFerretería El Tornillo Feliz\n249,00 EUR\nIVA incluido",
                              "attachments": [{"name": "FA-0137.pdf", "data": b64(PDF)}]}, ACCEPTED)
    [attachment] = envelope.attachments
    ref = attachment_ref(attachment_key("u1", "money_transaction", "item-1", 1, attachment), attachment)
    card = envelope_card(envelope_payload(envelope, [ref], "cli-1", "Claude"))
    assert card == InboxCard(title="FA-0137", text=("FA-0137", "Ferretería El Tornillo Feliz", "249,00 EUR", "…"),
                             files=(InboxCardFile("FA-0137.pdf", "pdf", len(PDF)),), sender="Claude",
                             sender_kind=SenderKind.APP)


def test_a_card_without_text_takes_its_first_files_name_and_a_key_item_names_its_connection_not_a_sender():
    payload = {"text": "", "attachments": [{"name": "receipt-andorinha.jpg", "kind": "jpeg", "size": 412},
                                           {"name": "garage-receipt.jpg", "kind": "jpeg"}],
               "client_id": INBOX_KEY_CLIENT_ID, "client_name": key_source_name("c0ffee12")}
    card = envelope_card(payload)
    assert (card.title, card.text, card.sender, card.sender_kind, card.key_connection) == (
        "receipt-andorinha.jpg", (), None, SenderKind.KEY, "c0ffee12")
    assert card.files == (InboxCardFile("receipt-andorinha.jpg", "jpeg", 412), InboxCardFile("garage-receipt.jpg",
                                                                                             "jpeg", None))
    assert envelope_card({}) == InboxCard(title="")
