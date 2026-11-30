"""The index restore's pure parts (src/domain/user_data_import.py): which archive records become stored documents, the
addresses an archive's mail came from, the facts part's `archived_fact` and manifest check, and the report's JSON. The end-to-end behaviour is
tests/unit/services/test_user_data_import_service.py."""
from datetime import datetime, timezone

import pytest

from src.domain.entities import FactEntity, FactState, FactType, FactVisibility
from src.domain.fact_lifecycle import LIFECYCLE_EVENTS_CAP
from src.domain.user_data_export import EXPORT_FORMAT, EXPORT_VERSION, to_jsonable
from src.domain.fact_review_rules import profile_question_id
from src.domain.profile_answers import person_point_key, place_point_key
from src.domain.user_data_import import (
    CONFIRMED_PEOPLE_FILE, IMPORT_DOCUMENT_BATCH_LINES, MEMORY_PARTS, PROFILE_ANSWERS_FILE, archived_confirmed_people,
    archived_profile_answers,
    FACTS_FILE, IMPORT_BATCH_MAX_LINES, IMPORT_FACTS_BATCH_LINES, READ_FILES, ImportPart, ImportRefusal, ImportRefused,
    ImportReport, SkipReason, archived_fact, archived_mail_addresses, check_format, check_manifest, indexing_cursors,
    mail_document, parse_batch, stored_transcript,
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
        "facts": {"imported": 0, "present": 0, "invalid": 0, "skipped": None},
        "confirmed_people": {"imported": 0, "present": 0, "invalid": 0, "skipped": None},
        "profile_answers": {"imported": 0, "present": 0, "invalid": 0, "skipped": None},
        "drives": []}


# ------------------------------------------------------------------------------------- the facts part

MANIFEST = {"format": EXPORT_FORMAT, "version": EXPORT_VERSION, "user_id": "usr-1", "account_id": "acc-1"}
SAME = dict(archive_user_id="usr-1", archive_account_id="acc-1", user_id="usr-1", account_id="acc-1")
INTO_OTHER = dict(archive_user_id="usr-1", archive_account_id="acc-1", user_id="usr-2", account_id="acc-2")
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
DROPPED = object()      # as an override in `archived`: the field is not in the record


def archived(**over):
    """One `memory/facts.jsonl` record's data as the export writes it (`to_jsonable` of the stored document)."""
    fact = FactEntity(id="fact-1", account_id="acc-1", created_by_user_id="usr-1", lineage_id="lin-1",
                      text="User has a daughter, Ana", type=FactType.EVENT, tags=["family"],
                      metadata={"name": "Ana"}, created_at=T0, valid_from=T0, last_updated=T0, reported_date=T0,
                      vector=[0.1, 0.2], tags_vector=[0.3], metadata_vector=[0.4], label_vector=[0.5],
                      label_words=["daughter", "Ana"], people=[{"name": "Ana", "role": "daughter"}])
    data = to_jsonable(fact.model_dump())
    data["context_priority_rank"] = 3
    data.update(over)
    return {k: v for k, v in data.items() if v is not DROPPED}


@pytest.mark.parametrize("manifest, format_ok, manifest_refusal", [
    (MANIFEST, True, None),
    ({**MANIFEST, "user_id": "usr-2"}, True, ImportRefusal.WRONG_USER),
    ({**MANIFEST, "account_id": "acc-2"}, True, ImportRefusal.WRONG_ACCOUNT),
    ({**MANIFEST, "version": EXPORT_VERSION + 1}, False, ImportRefusal.BAD_FORMAT),
    ({**MANIFEST, "format": "other"}, False, ImportRefusal.BAD_FORMAT),
    ("not a manifest", False, ImportRefusal.BAD_FORMAT),
])
def test_check_format_reads_format_and_version_only_and_check_manifest_adds_the_owner(manifest, format_ok,
                                                                                      manifest_refusal):
    if format_ok:
        assert check_format(manifest) == manifest
    else:
        with pytest.raises(ImportRefused) as refused:
            check_format(manifest)
        assert refused.value.reason is ImportRefusal.BAD_FORMAT
    if manifest_refusal is None:
        assert check_manifest(manifest, "usr-1", "acc-1") == manifest
    else:
        with pytest.raises(ImportRefused) as refused:
            check_manifest(manifest, "usr-1", "acc-1")
        assert refused.value.reason is manifest_refusal


def test_the_facts_file_is_read_and_a_facts_batch_is_capped_lower():
    assert FACTS_FILE == "memory/facts.jsonl" and FACTS_FILE in READ_FILES
    assert IMPORT_FACTS_BATCH_LINES == 200 < IMPORT_BATCH_MAX_LINES
    line = '{"id": "x", "data": {}}'
    assert parse_batch({"manifest": MANIFEST, "part": "facts",
                        "lines": [line] * IMPORT_FACTS_BATCH_LINES}).part is ImportPart.FACTS
    with pytest.raises(ImportRefused) as refused:
        parse_batch({"manifest": MANIFEST, "part": "facts", "lines": [line] * (IMPORT_FACTS_BATCH_LINES + 1)})
    assert refused.value.reason is ImportRefusal.TOO_LARGE
    assert len(parse_batch({"manifest": MANIFEST, "part": "mail",
                            "lines": [line] * IMPORT_BATCH_MAX_LINES}).lines) == IMPORT_BATCH_MAX_LINES


def test_the_new_refusal_and_skip_values():
    assert ImportRefusal.EMBEDDING_UNAVAILABLE.value == "embedding_unavailable"
    assert (SkipReason.ID_TAKEN.value, SkipReason.OTHER_USER.value) == ("id_taken", "other_user")


def test_an_archived_fact_into_the_same_user_and_account_keeps_its_fields_without_vectors():
    fact = archived_fact("fact-1", archived(), **SAME)
    assert isinstance(fact, FactEntity)
    assert (fact.id, fact.account_id, fact.created_by_user_id, fact.lineage_id) == ("fact-1", "acc-1", "usr-1", "lin-1")
    assert (fact.text, fact.tags, fact.metadata) == ("User has a daughter, Ana", ["family"], {"name": "Ana"})
    assert fact.created_at == T0 and fact.reported_date == T0
    assert fact.label_words == ["daughter", "Ana"] and fact.people == [{"name": "Ana", "role": "daughter"}]
    assert (fact.vector, fact.tags_vector, fact.metadata_vector, fact.label_vector) == (None, None, None, None)


# Rule 1: the record's own id, a valid Firestore document id.
@pytest.mark.parametrize("record_id, data_id", [
    ("fact-2", "fact-1"), ("", ""), ("a/b", "a/b"), (".", "."), ("..", ".."), ("__x__", "__x__"),
    ("f" * 1501, "f" * 1501), ("é" * 751, "é" * 751),
])
def test_rule_1_an_id_that_is_not_the_records_own_valid_document_id_is_none(record_id, data_id):
    assert archived_fact(record_id, archived(id=data_id), **SAME) is None


@pytest.mark.parametrize("record_id", ["__", "f" * 1500, "fact_1"])
def test_rule_1_edge_ids_that_firestore_accepts_are_kept(record_id):
    assert isinstance(archived_fact(record_id, archived(id=record_id), **SAME), FactEntity)


# Rule 2: vectors, the rank and unknown keys are dropped before validation.
def test_rule_2_vectors_rank_and_unknown_keys_are_dropped_before_validation():
    data = archived(vector="not a vector", label_vector={"0": 1.0}, context_priority_rank="x", note="left over")
    fact = archived_fact("fact-1", data, **SAME)
    assert isinstance(fact, FactEntity) and fact.vector is None and fact.label_vector is None
    assert archived_fact("fact-1", archived(account_id=DROPPED, created_by_user_id=DROPPED, owner_id="acc-1"),
                         **INTO_OTHER) is None   # a legacy owner_id record: owner_id is no FactEntity field


# Rule 3: visibility as the store reads it; another member's private fact is left out.
@pytest.mark.parametrize("stored, read", [
    (DROPPED, FactVisibility.ACCOUNT_SHARED), ("private", FactVisibility.USER_PRIVATE),
    ("user_private", FactVisibility.USER_PRIVATE), ("account_shared", FactVisibility.ACCOUNT_SHARED),
])
def test_rule_3_visibility_reads_as_the_store_reads_it(stored, read):
    assert archived_fact("fact-1", archived(visibility=stored), **SAME).visibility is read


@pytest.mark.parametrize("visibility", ["private", "user_private"])
@pytest.mark.parametrize("target", [SAME, INTO_OTHER], ids=["same", "other"])
def test_rule_3_a_private_fact_of_another_member_is_other_user(visibility, target):
    data = archived(visibility=visibility, created_by_user_id="usr-2")
    assert archived_fact("fact-1", data, **target) is SkipReason.OTHER_USER
    shared = archived_fact("fact-1", archived(created_by_user_id="usr-2"), **target)
    assert isinstance(shared, FactEntity)


# Rule 4: tenancy.
def test_rule_4_into_the_same_user_and_account_a_record_of_another_account_is_none_and_fields_are_kept():
    assert archived_fact("fact-1", archived(account_id="acc-2"), **SAME) is None
    kept = archived_fact("fact-1", archived(created_by_user_id="usr-2"), **SAME)
    assert (kept.account_id, kept.created_by_user_id) == ("acc-1", "usr-2")


@pytest.mark.parametrize("target", [
    INTO_OTHER, {**SAME, "user_id": "usr-2"}, {**SAME, "account_id": "acc-2"},
], ids=["other-user-and-account", "other-user", "other-account"])
def test_rule_4_into_anyone_else_every_fact_takes_the_callers_account_and_user(target):
    for data in (archived(), archived(created_by_user_id="usr-2"), archived(account_id="acc-2")):
        fact = archived_fact("fact-1", data, **target)
        assert (fact.account_id, fact.created_by_user_id) == (target["account_id"], target["user_id"])
        assert fact.lineage_id == "lin-1" and fact.text == "User has a daughter, Ana"


# Rule 5: the trail keeps the newest LIFECYCLE_EVENTS_CAP entries.
def test_rule_5_lifecycle_events_are_cut_to_the_newest_cap_with_their_times_read_back():
    events = [{"at": f"2026-01-{1 + i % 28:02d}T00:00:00+00:00", "from": None, "to": "current", "actor": "a",
               "reason": f"r{i}"} for i in range(LIFECYCLE_EVENTS_CAP + 5)]
    fact = archived_fact("fact-1", archived(lifecycle_events=events), **SAME)
    assert [e["reason"] for e in fact.lifecycle_events] == [f"r{i}" for i in range(5, LIFECYCLE_EVENTS_CAP + 5)]
    assert fact.lifecycle_events[0]["at"] == datetime(2026, 1, 6, tzinfo=timezone.utc)
    odd = archived_fact("fact-1", archived(lifecycle_events=[{"at": "soon", "reason": "r"}]), **SAME)
    assert odd.lifecycle_events == [{"at": "soon", "reason": "r"}]


# Rule 6: everything else as FactEntity validates it.
def test_rule_6_type_directive_state_lineage_and_dates_come_back_as_validated():
    data = archived(text="mother is Maria", type="principle", directive=True, state="stale", version=2,
                    replaces_fact_id="fact-0", superseded_by="fact-3", is_current=False,
                    valid_to="2026-02-01T00:00:00+00:00", stale_since="2026-02-02T00:00:00+00:00",
                    people=[{"name": "Maria Doe", "role": "mother"}], metadata={"likes": "tea"})
    fact = archived_fact("fact-1", data, **SAME)
    assert (fact.type, fact.directive, fact.state) == (FactType.PRINCIPLE, True, FactState.STALE)
    assert (fact.version, fact.replaces_fact_id, fact.superseded_by, fact.is_current) == (2, "fact-0", "fact-3", False)
    assert fact.valid_to == datetime(2026, 2, 1, tzinfo=timezone.utc)
    assert fact.stale_since == datetime(2026, 2, 2, tzinfo=timezone.utc)
    assert fact.people == [{"name": "Maria Doe", "role": "mother"}] and fact.metadata == {"likes": "tea"}


@pytest.mark.parametrize("change", [
    {"type": "bogus"}, {"state": "gone"}, {"created_at": "yesterday"}, {"text": DROPPED}, {"lineage_id": DROPPED},
    {"version": "two"},
    # the fields FactEntity would fill from the clock: an archived fact carries them
    {"created_at": DROPPED}, {"valid_from": DROPPED}, {"last_updated": DROPPED}, {"reported_date": None},
])
def test_rule_6_a_record_that_does_not_validate_is_none(change):
    assert archived_fact("fact-1", archived(**change), **SAME) is None


def test_the_facts_report_counts_like_the_mail_and_skips_by_reason():
    report = ImportReport()
    report.facts.imported, report.facts.present, report.facts.invalid = 3, 1, 2
    report.facts.skip(SkipReason.ID_TAKEN)
    report.facts.skip(SkipReason.OTHER_USER)
    report.facts.skip(SkipReason.OTHER_USER)
    out = report.to_json()
    assert out["facts"] == {"imported": 3, "present": 1, "invalid": 2, "skipped": None,
                            "skipped_counts": {"id_taken": 1, "other_user": 2}}
    assert set(out) == {"mail", "mail_state", "transcripts", "facts", "confirmed_people", "profile_answers", "drives"}


# ------------------------------------------------------------------- the confirmed people list and the profile answers

ANSWERED = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
ROME = place_point_key("Rome", "")
DOE_MENTION = person_point_key("lin-fact-2", "Doe")


def people_record(**over):
    """`memory/confirmed_people.jsonl`'s one record's data as the export writes it (`to_jsonable` of the stored list)."""
    data = {"account_id": "acc-1", "source": "owner_script", "confirmed_at": ANSWERED.isoformat(),
            "user": {"name": "Alex Doe", "forms": ["Alex"]},
            "people": [{"name": "Maria Doe", "forms": ["Mia"], "relation": "mother", "entry_id": 1},
                       {"name": "Ana Doe", "forms": ["Ana"], "relation": "daughter", "entry_id": 2},
                       {"name": "Hanna Doe", "forms": [], "relation": "sister", "entry_id": 4}],
            "next_entry_id": 5}
    data.update(over)
    return {k: v for k, v in data.items() if v is not DROPPED}


def answers_record(**over):
    """`memory/profile_answers.jsonl`'s one record's data as the export writes it (datetimes as ISO strings)."""
    data = {"account_id": "acc-1", "updated_at": ANSWERED.isoformat(),
            "places": [{"key": ROME, "city": "Rome", "country": "", "resolution": "atlas", "geonameid": "2000",
                        "question_id": profile_question_id("acc-1", ROME), "answered_at": ANSWERED.isoformat()}],
            "people": [{"key": DOE_MENTION, "lineage_id": "lin-fact-2", "mention": "Doe", "resolution": "not_listed",
                        "name": "", "question_id": profile_question_id("acc-1", DOE_MENTION),
                        "answered_at": ANSWERED.isoformat()}],
            "dates": []}
    data.update(over)
    return data


def test_the_two_documents_are_read_and_each_batch_is_one_line():
    assert {CONFIRMED_PEOPLE_FILE, PROFILE_ANSWERS_FILE} <= set(READ_FILES)
    assert (CONFIRMED_PEOPLE_FILE, PROFILE_ANSWERS_FILE) == ("memory/confirmed_people.jsonl",
                                                             "memory/profile_answers.jsonl")
    line = '{"id": "acc-1", "data": {}}'
    for part in (ImportPart.CONFIRMED_PEOPLE, ImportPart.PROFILE_ANSWERS):
        assert part in MEMORY_PARTS
        assert parse_batch({"manifest": MANIFEST, "part": part.value, "lines": [line]}).lines == (line,)
        with pytest.raises(ImportRefused) as refused:
            parse_batch({"manifest": MANIFEST, "part": part.value, "lines": [line, line]})
        assert refused.value.reason is ImportRefusal.TOO_LARGE
    assert IMPORT_DOCUMENT_BATCH_LINES == 1


def test_an_archived_people_list_keeps_names_relations_entry_ids_and_its_source():
    people, source = archived_confirmed_people("acc-1", people_record(), archive_account_id="acc-1")
    assert source == "owner_script"
    assert people.user.name == "Alex Doe" and people.user.forms == ("Alex",)
    assert [(p.name, p.relation, p.entry_id) for p in people.people] == [
        ("Maria Doe", "mother", 1), ("Ana Doe", "daughter", 2), ("Hanna Doe", "sister", 4)]
    assert people.next_entry_id == 5


@pytest.mark.parametrize("record_id, change", [
    ("acc-2", {}),                                                       # the record id is not the archive's account
    ("acc-1", {"account_id": "acc-2"}),                                  # the document names another account
    ("acc-1", {"account_id": DROPPED}),                                  # names no account
    ("acc-1", {"source": "model_guess"}),                                # not an owner's confirmation
    ("acc-1", {"user": {"name": ""}}),                                   # the model refuses it: no user name
    ("acc-1", {"people": [{"name": "Maria Doe", "relation": "Mother"}]}),   # a relation that is not lowercase
    ("acc-1", {"people": [{"name": "Alex Doe", "relation": "mother"}]}),    # a name used twice
    ("acc-1", {"next_entry_id": 2}),                                     # an id not below the counter
])
def test_a_people_record_that_is_not_the_archives_list_is_none(record_id, change):
    assert archived_confirmed_people(record_id, people_record(**change), archive_account_id="acc-1") is None


def test_archived_answers_into_the_same_account_keep_every_field_and_read_the_times_back():
    answers = archived_profile_answers("acc-1", answers_record(), archive_account_id="acc-1", account_id="acc-1")
    place = answers.places[ROME]
    assert (place.city, place.resolution, place.geonameid, place.answered_at) == ("Rome", "atlas", "2000", ANSWERED)
    assert place.question_id == profile_question_id("acc-1", ROME)
    person = answers.people[DOE_MENTION]
    assert (person.lineage_id, person.mention, person.resolution) == ("lin-fact-2", "Doe", "not_listed")
    assert answers.dates == {}


def test_archived_answers_into_another_account_name_the_callers_questions_and_keep_the_fact_lineages():
    answers = archived_profile_answers("acc-1", answers_record(), archive_account_id="acc-1", account_id="acc-2")
    assert answers.places[ROME].question_id == profile_question_id("acc-2", ROME)
    assert answers.people[DOE_MENTION].question_id == profile_question_id("acc-2", DOE_MENTION)
    assert answers.people[DOE_MENTION].lineage_id == "lin-fact-2"
    assert answers.places[ROME].answered_at == ANSWERED
    same = archived_profile_answers("acc-1", answers_record(), archive_account_id="acc-1", account_id="acc-1")
    assert {k: (a.key, a.resolution, a.geonameid) for k, a in answers.places.items()} == {
        k: (a.key, a.resolution, a.geonameid) for k, a in same.places.items()}


@pytest.mark.parametrize("record_id, change", [
    ("acc-2", {}),                                                       # the record id is not the archive's account
    ("acc-1", {"account_id": "acc-2"}),                                  # the document names another account
    ("acc-1", {"places": "Rome"}),                                       # not a list
    ("acc-1", {"places": [{"key": ROME, "city": "Rome", "resolution": "atlas", "answered_at": "2026-11-10"}]}),
    ("acc-1", {"places": [{"key": ROME, "city": "Rome", "resolution": "atlas", "geonameid": "2000",
                           "answered_at": "yesterday"}]}),               # not an instant
    ("acc-1", {"people": [{"key": "place:x", "resolution": "unknown", "answered_at": "2026-11-10T09:00:00+00:00"}]}),
])
def test_an_answers_record_that_is_not_the_archives_answers_is_none(record_id, change):
    assert archived_profile_answers(record_id, answers_record(**change), archive_account_id="acc-1",
                                    account_id="acc-1") is None


def test_the_report_carries_the_two_documents_in_the_part_shape():
    report = ImportReport()
    report.confirmed_people.imported = 1
    report.profile_answers.present = 1
    out = report.to_json()
    assert out["confirmed_people"] == {"imported": 1, "present": 0, "invalid": 0, "skipped": None}
    assert out["profile_answers"] == {"imported": 0, "present": 1, "invalid": 0, "skipped": None}
