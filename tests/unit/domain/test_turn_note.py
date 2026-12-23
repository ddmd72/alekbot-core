"""The bot's note on its own reply in any project (`domain/turn_note.py`, alek-ops `designs/learning_state_layer.md`
§3): the three keys the model writes, the check that reads them from an answer, and the rule that keeps only the latest
run's note (two quick messages, or a background run racing an owner turn: the run that started later keeps the latest
note)."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.turn_note import (
    NOTE_DESCRIPTIONS,
    NOTE_KEYS,
    NOTE_PART_MAX_CHARS,
    TurnNote,
    ReplyNote,
    note_after_reply,
    note_from_answer,
)

T0 = datetime(2026, 12, 18, 19, 21, tzinfo=timezone.utc)
NOTE = ReplyNote(reply_purpose="step 3 of 5: two counter questions, pick the one that asks where",
                 expected_answer="the second; a wrong pick means the question word is still read as a statement",
                 next_step="two more items like it, then mixed ones")
LATER = ReplyNote(reply_purpose="step 4 of 5: practice with four questions",
                  expected_answer="four questions with a question word", next_step="the free task")
STORED = TurnNote(**NOTE.model_dump(), run_started_at=T0)


def test_the_keys_are_the_models_contract_and_each_has_its_description():
    # The answer object's keys are a contract with the model and with the Learning answer token: pinned here, once.
    assert NOTE_KEYS == ("reply_purpose", "expected_answer", "next_step")
    assert set(NOTE_DESCRIPTIONS) == set(NOTE_KEYS)
    for key in NOTE_KEYS:
        assert NOTE_DESCRIPTIONS[key].startswith("Your own note on this reply, one of three parts.")
        assert NOTE_DESCRIPTIONS[key].endswith("Required on every turn and never empty.")
        # Generic for every project: the Learning type's own text adds what the note means in a lesson.
        assert not any(word in NOTE_DESCRIPTIONS[key].lower() for word in ("learner", "lesson", "tutor", "phrase"))
        # Each part speaks of this reply only, never of the project's work in progress (owner 2026-12-19).
        assert "in progress" not in NOTE_DESCRIPTIONS[key] and "this reply" in NOTE_DESCRIPTIONS[key]


@pytest.mark.parametrize("answer, note", [
    ({"full_response": "...", **NOTE.model_dump()}, NOTE),
    ({**NOTE.model_dump(), "next_step": "  "}, None),                    # blank after trimming
    ({**NOTE.model_dump(), "expected_answer": ""}, None),
    ({k: v for k, v in NOTE.model_dump().items() if k != "reply_purpose"}, None),   # a key missing
    ({**NOTE.model_dump(), "next_step": ["two more items"]}, None),       # not a string
    ({**NOTE.model_dump(), "reply_purpose": None}, None),
    ({"full_response": "prose only"}, None),
], ids=["present", "blank", "empty", "missing", "not-a-string", "null", "none-at-all"])
def test_an_answer_carries_a_note_only_with_all_three_parts_non_blank(answer, note):
    assert note_from_answer(answer) == note


def test_the_parts_are_kept_as_written():
    padded = note_from_answer({**NOTE.model_dump(), "next_step": "  then mixed ones\n"})
    assert padded is not None and padded.next_step == "  then mixed ones\n"


def test_a_note_replaces_the_stored_one_and_clears_a_miss():
    after = note_after_reply(STORED, LATER, T0 + timedelta(minutes=3))
    assert after == TurnNote(**LATER.model_dump(), run_started_at=T0 + timedelta(minutes=3))
    missed = STORED.model_copy(update={"missed_at": T0 + timedelta(minutes=1)})
    cleared = note_after_reply(missed, LATER, T0 + timedelta(minutes=3))
    assert cleared is not None and cleared.missed_at is None and cleared.reply_purpose == LATER.reply_purpose


def test_the_first_note_is_stored_and_a_first_reply_without_one_marks_nothing():
    first = note_after_reply(None, NOTE, T0)
    assert first == STORED
    assert note_after_reply(None, None, T0) is None


def test_a_reply_without_a_note_marks_the_stored_note_missed_from_its_run():
    after = note_after_reply(STORED, None, T0 + timedelta(minutes=2))
    assert after == STORED.model_copy(update={"missed_at": T0 + timedelta(minutes=2)})
    assert after.latest_reply_at == T0 + timedelta(minutes=2)


@pytest.mark.parametrize("stored, note, started", [
    (STORED, LATER, T0 - timedelta(seconds=1)),                                      # an older run's note
    (STORED, None, T0 - timedelta(seconds=1)),                                       # an older run's miss
    # A run that started after the note but before a later run's miss: the latest reply carried no note, and stays so.
    (STORED.model_copy(update={"missed_at": T0 + timedelta(minutes=5)}), LATER, T0 + timedelta(minutes=4)),
], ids=["older-note", "older-miss", "older-than-a-miss"])
def test_a_run_that_started_before_the_latest_reply_changes_nothing(stored, note, started):
    assert note_after_reply(stored, note, started) is None


def test_a_naive_stored_mark_reads_as_utc():
    naive = STORED.model_copy(update={"run_started_at": T0.replace(tzinfo=None)})
    assert note_after_reply(naive, LATER, T0 - timedelta(seconds=1)) is None
    assert note_after_reply(naive, LATER, T0) is not None      # the same instant: the later store wins


def test_a_blank_part_is_never_a_note():
    with pytest.raises(ValueError):
        ReplyNote(reply_purpose=" ", expected_answer="x", next_step="y")


def test_a_note_that_does_not_validate_counts_as_no_note_and_nothing_raises():
    # The store boundary never fails a turn because of the note: a blank part reaching it is a missed note.
    blank = ReplyNote.model_construct(reply_purpose="  ", expected_answer="x", next_step="y")
    assert note_after_reply(STORED, blank, T0 + timedelta(minutes=2)) == TurnNote(
        **NOTE.model_dump(), run_started_at=T0, missed_at=T0 + timedelta(minutes=2))
    assert note_after_reply(None, blank, T0) is None
    not_text = ReplyNote.model_construct(reply_purpose=None, expected_answer="x", next_step="y")
    assert note_after_reply(None, not_text, T0) is None


def test_a_part_over_the_cap_is_cut_to_it_never_refused():
    long_part = "a" * (NOTE_PART_MAX_CHARS + 50)
    after = note_after_reply(None, NOTE.model_copy(update={"next_step": long_part}), T0)
    assert after is not None and after.next_step == "a" * NOTE_PART_MAX_CHARS
    assert after.reply_purpose == NOTE.reply_purpose


def test_a_part_over_the_cap_ends_with_a_whole_word_and_a_shorter_one_stays_as_written():
    words = "practice " * 60                             # the 400th character falls inside a word
    assert words[NOTE_PART_MAX_CHARS - 1:NOTE_PART_MAX_CHARS + 1].isalpha()
    after = note_after_reply(None, NOTE.model_copy(update={"next_step": words, "reply_purpose": "two\n  lines "}), T0)
    assert after is not None and set(after.next_step.split()) == {"practice"}
    assert NOTE_PART_MAX_CHARS - len(" practice") <= len(after.next_step) <= NOTE_PART_MAX_CHARS
    assert after.reply_purpose == "two\n  lines "


def test_every_part_says_how_long_it_may_be_and_that_much_is_kept():
    assert all("Up to 50 words" in NOTE_DESCRIPTIONS[key] for key in NOTE_KEYS)
    fifty = " ".join(["lengthy"] * 50)
    after = note_after_reply(None, NOTE.model_copy(update={"next_step": fifty}), T0)
    assert after is not None and after.next_step == fifty
