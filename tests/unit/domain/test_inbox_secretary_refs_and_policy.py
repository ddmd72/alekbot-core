"""The inbox secretary's edges in the domain (decisions/inbox_secretary.md): an envelope's attachment key opens as a
delivered file (the secretary's batch names it as a ref the bot opens); a voice-note blob and a bare path do not; the
secretary's records folder holds outside content; a type's run cap is at least one and `wakes_bot` has no default."""
import pytest

from src.domain.file_ref import FileRefKind, classify_ref
from src.domain.inbox_envelope import is_envelope_attachment_key
from src.domain.owner_inbox_policy import InboxInvariants, Provenance
from src.domain.skill import is_delivered_ref
from src.domain.workspace import SECRETARY_RECORDS_FOLDER, is_outside_content

KEY = "owner-inbox/usr-1/money_transaction/8b76f2b79322b267/1-0123456789abcdef.pdf"


def test_an_envelope_attachment_key_is_a_delivered_ref():
    assert is_envelope_attachment_key(KEY) and is_delivered_ref(KEY) and classify_ref(KEY) is FileRefKind.DELIVERED


@pytest.mark.parametrize("ref", [
    "owner-inbox/usr-1/voice_note/n1.vnote",                                          # a voice note's blob
    "owner-inbox/usr-1/money_transaction/8b76f2b79322b267/0-0123456789abcdef.pdf",    # no attachment 0
    "owner-inbox/usr-1/money_transaction/8b76f2b79322b267/1-0123456789ABCDEF.pdf",    # the hash is lowercase hex
    "owner-inbox/usr-1/money_transaction/8b76f2b79322b267/1-0123456789abcdef.exe",    # not a kind's extension
    "owner-inbox/usr-1/money_transaction/1-0123456789abcdef.pdf",                     # no item folder
    "x/" + KEY,
])
def test_anything_else_under_the_inbox_bucket_is_not(ref):
    assert not is_envelope_attachment_key(ref) and classify_ref(ref) is not FileRefKind.DELIVERED


def test_the_secretarys_records_are_outside_content_and_the_folder_itself_is_not_a_record():
    assert is_outside_content(SECRETARY_RECORDS_FOLDER + "money_transaction/2026-10-20-0700.md")
    assert not is_outside_content(SECRETARY_RECORDS_FOLDER)
    assert not is_outside_content("references/money/journal.md")


def test_a_run_cap_below_one_is_refused():
    with pytest.raises(ValueError):
        InboxInvariants(provenance=Provenance.OUTSIDE, wakes_bot=False, run_max_items=0)


def test_wakes_bot_has_no_default():
    with pytest.raises(TypeError):
        InboxInvariants(provenance=Provenance.OUTSIDE)        # type: ignore[call-arg]
