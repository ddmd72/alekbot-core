"""The awaiting-answers list's model texts: the properties the owner's decisions fix (no example, no HDD name, no id to the owner)."""
from datetime import date, datetime, timezone

import pytest

from src.domain import project_awaiting_answers_texts as t
from src.domain.project_awaiting_answers import Asked, AskEntry


def _entry(question: str = "the hardware shop's price for 10 m² of roofing felt", **over) -> AskEntry:
    base = dict(user_id="u1", slug="garden-shed", entry_id="A2", number=2, asked=Asked.ASYNC_CALL, question=question,
                why="order the felt this week", since=date(2026, 12, 1),
                created_at=datetime(2026, 12, 1, 9, tzinfo=timezone.utc))
    base.update(over)
    return AskEntry(**base)


def _all_texts() -> list:
    entry = _entry(check_on=date(2026, 12, 10))
    return [t.AWAITING_ANSWERS_DESCRIPTION, *t.PARAM_DESCRIPTIONS.values(), t.AWAITING_ANSWERS_TITLE, t.AWAITING_ANSWERS_NONE_OPEN,
            t.RECORD_FIRST_SENTENCE, t.AWAITING_ANSWERS_EXPLAINED, t.awaiting_answers_part_text(True), t.awaiting_answers_part_text(False),
            t.reminder_text(entry), t.reminder_instruction(entry), t.recorded_result(entry),
            t.check_not_set(date(2026, 12, 10), t.CHECK_REASON_NOTE_LIMIT), t.refused(t.REASON_LOG_FULL)]


@pytest.mark.parametrize("text", _all_texts())
def test_no_text_has_an_example_or_the_hdd_name(text):
    low = text.lower()
    assert "e.g." not in low and "for example" not in low
    assert "waiting for" not in low


def test_the_reminder_text_stays_within_the_note_cap_and_carries_no_id():
    long = " ".join(f"w{n}" for n in range(60))[:200]
    text = t.reminder_text(_entry(long))
    assert len(text.split()) <= 25 and text.startswith("Check whether an answer came: w0 w1")
    assert "A2" not in t.reminder_text(_entry())


def test_the_recorded_result_names_the_id_and_the_check():
    assert "recorded as A2" in t.recorded_result(_entry())
    assert "A check is set for the morning of 2026-12-10." in t.recorded_result(_entry(check_on=date(2026, 12, 10)))


def test_the_header_names_the_tool_and_the_part_is_laid_out_by_whether_entries_exist():
    assert "awaiting_answers" in t.RECORD_FIRST_SENTENCE and t.AWAITING_ANSWERS_TOOL == "awaiting_answers"
    assert t.awaiting_answers_part_text(False) == f"{t.AWAITING_ANSWERS_TITLE}: Nothing is open now.\n{t.RECORD_FIRST_SENTENCE}"
    assert t.awaiting_answers_part_text(True) == f"{t.AWAITING_ANSWERS_TITLE}\n{t.RECORD_FIRST_SENTENCE}\n{t.AWAITING_ANSWERS_EXPLAINED}"


def test_a_check_that_could_not_be_set_offers_a_reminder_only_when_the_store_failed():
    day = date(2026, 12, 10)
    assert t.check_not_set(day, t.CHECK_REASON_NOTE_LIMIT).endswith("on that day.")
    assert "set a project reminder" in t.check_not_set(day, t.CHECK_REASON_NOTE_STORE)


def test_the_log_has_no_outside_party():
    assert "other" not in t.PARAM_DESCRIPTIONS["asked"].replace("another", "")
    assert "outside" not in t.AWAITING_ANSWERS_DESCRIPTION and "outside" not in t.reminder_instruction(_entry())


def test_the_refusal_prefix():
    assert t.refused("x") == "Tool error: nothing was recorded: x"


def test_the_part_variants_keep_the_instruction_only_where_the_tool_is_declared_and_the_read_worked():
    from src.domain.project_awaiting_answers_texts import (
        AWAITING_ANSWERS_UNREADABLE, RECORD_FIRST_SENTENCE, awaiting_answers_part_text,
    )
    assert RECORD_FIRST_SENTENCE in awaiting_answers_part_text(True) and RECORD_FIRST_SENTENCE in awaiting_answers_part_text(False)
    without = awaiting_answers_part_text(True, can_record=False)
    assert RECORD_FIRST_SENTENCE not in without and "recorded it with awaiting_answers" not in without
    assert RECORD_FIRST_SENTENCE not in awaiting_answers_part_text(False, can_record=False)
    unreadable = awaiting_answers_part_text(False, readable=False)
    assert AWAITING_ANSWERS_UNREADABLE in unreadable and RECORD_FIRST_SENTENCE not in unreadable
