"""The index restore's pure parts (src/domain/user_data_import.py): which archive records become stored documents, the
addresses an archive's mail came from, and the report's JSON. The end-to-end behaviour is
tests/unit/services/test_user_data_import_service.py."""
from datetime import datetime, timezone

import pytest

from src.domain.user_data_import import (
    ImportReport, SkipReason, archived_mail_addresses, indexing_cursors, mail_document, stored_transcript,
)

T1 = "2026-03-01T09:30:00+00:00"
NOW = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
MAIL = {"user_id": "usr-1", "email_id": "e1", "account_id": "acc-1", "source": "gmail", "subject": "Lease",
        "from_address": "clara@example.com", "email_date": T1, "indexed_at": T1, "consolidated_at": None,
        "card_state": "carded", "carded_at": T1, "card_vector": [0.1234567890123456789, 1e21],
        "card_text": "a removed v1 field", "embedding": [1.0]}


def test_a_mail_record_keeps_the_v1_record_and_the_card_fields_only():
    document = mail_document("usr-1_e1", MAIL, "usr-1")
    assert document["card_vector"] == [0.1234567890123456789, 1e21]
    assert document["carded_at"] == datetime(2026, 3, 1, 9, 30, tzinfo=timezone.utc)
    assert document["email_date"] == datetime(2026, 3, 1, 9, 30, tzinfo=timezone.utc)
    assert "card_text" not in document and "embedding" not in document


@pytest.mark.parametrize("record_id, change", [
    ("usr-1_e2", {}),                                  # the id is not its own
    ("usr-2_e1", {"user_id": "usr-2"}),                # another user's
    ("usr-1_e1", {"source": "outlook"}),               # not a Gmail mail
    ("usr-1_e1", {"subject": None}),                   # not a v1 record
    ("usr-1_e1", {"card_vector": ["x"]}),              # not a vector
    ("usr-1_e1", {"card_vector": [True, 1.0]}),        # booleans are not floats
    ("usr-1_e1", {"carded_at": "yesterday"}),          # not an instant
])
def test_a_record_that_is_not_this_users_gmail_mail_is_none(record_id, change):
    assert mail_document(record_id, {**MAIL, **change}, "usr-1") is None


def test_the_cursors_are_all_that_is_taken_of_an_archived_state():
    state = indexing_cursors({"user_id": "usr-1", "provider": "gmail", "indexed_through": T1,
                              "deletion_after": T1, "reconnect_notified": True}, "usr-1")
    assert state.indexed_through == datetime(2026, 3, 1, 9, 30, tzinfo=timezone.utc)
    assert state.purge is None and state.reconnect_notified is False and state.oldest_indexed_through is None
    assert indexing_cursors({"indexed_through": None}, "usr-1") is None
    assert indexing_cursors({"indexed_through": "soon"}, "usr-1") is None


def test_the_archives_mailboxes_are_the_manifests_and_the_windows():
    assert archived_mail_addresses({"mail_addresses": ["Alex@Example.com", "", 3]},
                                   {"deletion_mailbox": " alex.work@example.com "}) == {
        "alex@example.com", "alex.work@example.com"}
    assert archived_mail_addresses({}, None) == set()


def test_a_transcript_record_becomes_a_stored_transcript_last_used_now_and_not_retained():
    stored = stored_transcript({"user_id": "usr-1", "content_key": "audio:abc:1", "has_transcript": True,
                                "segments": [{"start_s": 1.5, "speaker": 1, "text": "Alex opens"}],
                                "retained_at": T1, "retained_reason": "disconnect", "transcribe_version": 3}, "usr-1", NOW)
    assert stored.last_used_at == NOW and stored.retained_at is None and stored.retained_reason == ""
    assert [(s.start_s, s.speaker, s.text) for s in stored.transcript.segments] == [(1.5, 1, "Alex opens")]
    assert stored.transcribe_version == 3


@pytest.mark.parametrize("record", [
    {"user_id": "usr-2", "content_key": "audio:abc:1"},
    {"user_id": "usr-1", "content_key": ""},
    {"user_id": "usr-1", "content_key": "https://example.com/a"},
    {"user_id": "usr-1", "content_key": "k", "has_transcript": True, "segments": ["text"]},
    {"user_id": "usr-1", "content_key": "k", "has_transcript": True, "segments": [{"start_s": "soon"}]},
])
def test_a_transcript_record_that_is_not_one_is_none(record):
    assert stored_transcript(record, "usr-1", NOW) is None


def test_the_report_json_names_every_part_and_counts_skips_by_reason():
    report = ImportReport()
    report.mail.skipped = SkipReason.WINDOW_OPEN
    report.transcripts.skip(SkipReason.NO_DRIVE)
    report.transcripts.skip(SkipReason.NO_DRIVE)
    assert report.to_json() == {
        "mail": {"imported": 0, "present": 0, "invalid": 0, "skipped": "window_open"},
        "mail_state": {"imported": 0, "present": 0, "invalid": 0, "skipped": None},
        "transcripts": {"imported": 0, "present": 0, "invalid": 0, "skipped": None, "skipped_counts": {"no_drive": 2}},
        "drives": []}
