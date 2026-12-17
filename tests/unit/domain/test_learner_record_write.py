"""`learner_record` builds a Learning project's lines in code (`domain/learner_record_write.py`): the word clock computed
when a result is written, one result per word a day, no code field from the model, an append-only journal, one profile
record, and `due_today` computed at the call. The template is the shipped Learning type's."""
from datetime import date, timedelta

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import (
    due_today_result,
    learner_kind,
    learner_registries,
    write_learner_record,
)
from src.domain.project_registry import read_registry
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.word_schedule import ROUND_CAP, WordClock, clock_from_fields

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS, JOURNAL, PROFILE = (TEMPLATE.ledgers_with_role(role)[0]
                           for role in (RegistryRole.WORDS, RegistryRole.JOURNAL, RegistryRole.PROFILE))


def _write(ledger, text: str, today: date = DAY, **args):
    return write_learner_record(TEMPLATE, ledger, text, "", args, today=today)


def _clock(text: str, record_id: str) -> WordClock:
    record = next(r for r in read_registry(text, WORDS) if r.record_id == record_id)
    assert record.fields is not None
    clock = clock_from_fields(record.fields)
    assert clock is not None
    return clock


def test_the_tool_names_its_three_files_by_kind():
    assert [learner_kind(r) for r in learner_registries(TEMPLATE.registries())] == ["word", "journal", "profile"]


def test_an_added_word_starts_its_clock_today_and_reads_back():
    out = _write(WORDS, "", op="add", word="das Haus", meaning="the house", use="say")
    assert out.written and out.record_id == "W1" and out.message.startswith("Tool note: added W1 to words.md")
    clock = _clock(out.text, "W1")
    assert (clock.added, clock.step, clock.due, clock.recheck, clock.lapses, clock.history) == (DAY, 0, DAY, None, 0, ())


def test_a_result_is_computed_into_the_clock_when_it_is_written():
    text = _write(WORDS, "", op="add", word="das Haus").text
    out = _write(WORDS, text, op="update", id="W1", result="pass")
    assert out.written
    clock = _clock(out.text, "W1")
    assert (clock.step, clock.due, len(clock.history)) == (1, DAY + timedelta(days=1), 1)
    failed = _write(WORDS, out.text, today=DAY + timedelta(days=1), op="update", id="W1", result="fail")
    clock = _clock(failed.text, "W1")
    assert (clock.step, clock.recheck, clock.lapses) == (1, DAY + timedelta(days=2), 1)


def test_a_second_result_of_one_word_the_same_day_is_refused_with_a_tool_note():
    text = _write(WORDS, "", op="add", word="die Tür").text
    first = _write(WORDS, text, op="update", id="W1", result="fail")
    second = _write(WORDS, first.text, op="update", id="W1", result="pass")
    assert not second.written and second.text == first.text
    assert second.message.startswith("Tool note: nothing was written:") and "already has today's result, fail" in \
        second.message


@pytest.mark.parametrize("field", ["step", "due", "recheck", "lapses", "history", "added"])
def test_the_model_never_sets_a_code_field(field):
    text = _write(WORDS, "", op="add", word="der Tisch").text
    out = _write(WORDS, text, op="update", id="W1", **{field: "3"})
    assert not out.written and f"{field} is not a field of word" in out.message


def test_a_word_already_held_is_not_added_again():
    text = _write(WORDS, "", op="add", word="das Haus").text
    out = _write(WORDS, text, op="add", word="  das  haus ")
    assert not out.written and "already W1" in out.message


def test_a_result_needs_the_word_added_first_and_belongs_to_words_only():
    assert "update, on the word once it is added" in _write(WORDS, "", op="add", word="das Brot", result="pass").message
    assert "result belongs to a word" in _write(JOURNAL, "", op="add", about="note", entry="x", result="pass").message


def test_the_journal_is_dated_by_code_and_never_changed():
    out = _write(JOURNAL, "", op="add", about="call", entry="ten minutes of free talk")
    assert out.written and out.line == f"J1 · {DAY.isoformat()} · call · ten minutes of free talk"
    assert "never changed" in _write(JOURNAL, out.text, op="update", id="J1", entry="fifteen").message


def test_the_profile_is_one_record_written_by_add_or_update():
    first = _write(PROFILE, "", op="update", language="German", minutes_per_day="20", window_start="07:30")
    assert first.written and first.line == "PR1 · German · 20 · 07:30 · - · -"    # how_to_talk, modes not said yet
    second = _write(PROFILE, first.text, op="add", minutes_per_day="30")
    assert second.written and second.line == "PR1 · German · 30 · 07:30 · - · -"
    assert "window_start must be" in _write(PROFILE, second.text, op="update", window_start="25:00").message


def test_due_today_lists_the_round_most_overdue_first_capped():
    text = ""
    for n in range(ROUND_CAP + 2):
        text = _write(WORDS, text, today=DAY - timedelta(days=n), op="add", word=f"wort{n}").text
    answer = due_today_result(WORDS, text, DAY)
    lines = answer.splitlines()
    assert lines[0] == (f"Tool note: {ROUND_CAP} words are due on {DAY.isoformat()}, the most overdue first. 2 more "
                        "are due and wait for tomorrow's round.")
    # each line names the direction the word is asked in; a new word is asked from the word to its meaning
    assert lines[1].startswith(f"W{ROUND_CAP + 2} · wort{ROUND_CAP + 1} · word to meaning · due since") \
        and len(lines) == ROUND_CAP + 1
    assert due_today_result(WORDS, "", DAY) == f"Tool note: no word is due on {DAY.isoformat()}."


def test_a_journal_entry_written_today_is_not_written_again_whitespace_aside():
    first = _write(JOURNAL, "", op="add", about="call", entry="ten minutes of free talk")
    again = _write(JOURNAL, first.text, op="add", about="call", entry="  ten minutes  of free\ntalk ")
    assert not again.written and again.text == first.text
    assert again.message.startswith("Tool note: nothing was written:") and "already holds this entry for today as J1" \
        in again.message


def test_a_different_journal_entry_or_the_same_one_the_next_day_is_written():
    first = _write(JOURNAL, "", op="add", about="call", entry="ten minutes of free talk")
    other = _write(JOURNAL, first.text, op="add", about="call", entry="fifteen minutes of free talk")
    assert other.written and other.record_id == "J2"
    tomorrow = DAY + timedelta(days=1)
    next_day = _write(JOURNAL, other.text, today=tomorrow, op="add", about="call", entry="ten minutes of free talk")
    assert next_day.written and next_day.line == f"J3 · {tomorrow.isoformat()} · call · ten minutes of free talk"


def test_the_profile_declares_how_to_talk_and_the_tool_writes_it_whole():
    assert PROFILE.field("how_to_talk") is not None
    first = _write(PROFILE, "", op="add", language="German", how_to_talk="explain in English, short turns")
    assert first.written
    second = _write(PROFILE, first.text, op="update", how_to_talk="explain in German")

    record = read_registry(second.text, PROFILE)[0]
    assert record.fields["how_to_talk"] == "explain in German" and record.fields["language"] == "German"



# --- the day of a word's last measure, read back from its code-dated `measure` entries (U3 rework) --------------------

from src.domain.learner_record_write import last_measure_on  # noqa: E402


def test_the_last_measure_day_is_read_from_the_code_dated_entries():
    out = _write(WORDS, "", op="add", word="Tisch", meaning="table")
    assert out.written, out.message
    text = _write(WORDS, out.text, today=DAY + timedelta(days=3), op="reset", id=out.record_id,
                  measure="back to the first step after the leech").text
    text = _write(WORDS, text, today=DAY + timedelta(days=5), op="update", id=out.record_id, meaning="a table",
                  measure="the meaning reworded").text
    record = next(r for r in read_registry(text, WORDS) if r.record_id == out.record_id)
    assert record.fields is not None
    assert last_measure_on(record.fields["measure"], DAY + timedelta(days=9)) == DAY + timedelta(days=5)


@pytest.mark.parametrize("measure, expected", [
    ("", None),
    ("tried a picture", None),                                   # no code date: not an entry code wrote
    ("2026-03-01 park: one; 2026-03-04 reset: two", date(2026, 3, 4)),
    ("2026-03-01 park: one; 2026-04-30 a later day in the text", date(2026, 3, 1)),   # after today: not code's date
])
def test_only_a_code_date_up_to_today_counts(measure, expected):
    assert last_measure_on(measure, DAY + timedelta(days=5)) == expected
