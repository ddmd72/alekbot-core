"""The voice note type's contract with the phone and the inbox (docs/10_rfcs/VOICE_NOTES_RFC.md §8, §10)."""
import hashlib
import uuid
from datetime import date

import pytest

from src.domain.owner_inbox_policy import InboxInvariants, OptionEffect, InboxSchedule
from src.domain.voice_note import VOICE_NOTE_POLICY, note_submit_message, voice_note_file_path
from src.domain.workspace import parse_workspace_path

NOTE_ID = uuid.UUID("9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c")


def test_the_signed_message_is_pinned_byte_for_byte():
    message = note_submit_message(NOTE_ID, hashlib.sha256(b"abc").digest(), 1797240600)

    assert message == (b"alek-app-key-v2\nnote_submit\n9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c\n"
                       b"ungWv48Bz-pBQUDeXa4iI7ADYaOWF3qctBD_YfIAFa0\n1797240600")


def test_a_body_digest_of_the_wrong_size_is_refused():
    with pytest.raises(ValueError):
        note_submit_message(NOTE_ID, b"short", 1)


def test_a_kept_notes_file_is_a_valid_workspace_path_per_month():
    path = voice_note_file_path(date(2026, 12, 14))

    assert path == "references/voice-notes/2026-12.md"
    assert parse_workspace_path(path)


def test_the_policy_holds_its_invariants_and_offers_discard_to_the_cabinet():
    invariants = VOICE_NOTE_POLICY.invariants

    assert isinstance(invariants, InboxInvariants)
    assert VOICE_NOTE_POLICY.settings.schedule is InboxSchedule.DAILY
    assert {o.name: o.effect for o in invariants.options} == {
        "accept": OptionEffect.ACCEPT, "defer": OptionEffect.DEFER, "discard": OptionEffect.DISCARD}
