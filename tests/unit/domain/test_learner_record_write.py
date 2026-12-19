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


def test_the_tool_names_its_five_files_by_kind():
    assert [learner_kind(r) for r in learner_registries(TEMPLATE.registries())] == [
        "word", "block", "journal", "profile", "target"]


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
                        "are due; they wait for a later day, and code brings them back.")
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


# --- topics, blocks and the lesson cap ------------------------------------------------------------------------------

BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]
TOPICS = "B1 · Topic one · Block one · open\nB2 · Topic one · Block two · open\n"
OLD_WORD = "W1 · phrase old · meaning old · say · - · 2026-03-01 · 0 · 2026-03-01 · - · 0 · - · - · -"


def _phrase(text: str, n: int, block: str = "B1", today: date = DAY, **args):
    return write_learner_record(TEMPLATE, WORDS, text, "", {"op": "add", "word": f"phrase {n}", "meaning": f"meaning {n}",
                                                            "block": block, **args}, today=today, blocks_text=TOPICS)


def _three(text: str = "", block: str = "B1") -> str:
    for n in (1, 2, 3):
        out = _phrase(text, n, block)
        assert out.written, out.message
        text = out.text
    return text


def test_an_old_word_line_without_block_or_origin_still_reads_and_takes_a_result():
    record = read_registry(OLD_WORD, WORDS)[0]
    assert record.fields is not None and record.fields["block"] == "" and record.fields["origin"] == ""
    out = _write(WORDS, OLD_WORD, op="update", id="W1", result="pass")
    assert out.written and out.line == ("W1 · phrase old · meaning old · say · - · 2026-03-01 · 1 · 2026-03-03 · - · 0 · "
                                        "2026-03-02 pass · - · - · - · -")


def test_three_phrases_of_a_block_pass_and_a_fourth_the_same_day_is_refused_naming_the_rule():
    text = _three()
    fourth = _phrase(text, 4)
    assert not fourth.written and fourth.text == text
    assert fourth.message == ("Tool note: nothing was written: B1 already has three new phrases today - the lesson's "
                              "three. A fourth is added only when the learner asked for more in this conversation; then "
                              "send it again with asked_for_more.")


@pytest.mark.parametrize("args, today, block, written", [
    ({"asked_for_more": True}, DAY, "B1", True),                  # the learner asked for more
    ({"asked_for_more": "true"}, DAY, "B1", True),
    ({"asked_for_more": False}, DAY, "B1", False),
    ({}, DAY + timedelta(days=1), "B1", True),                    # another day: a new lesson
    ({}, DAY, "B2", True),                                        # another block: another lesson
    ({}, DAY, "b01", False),                                      # the same block, spelled otherwise
])
def test_a_fourth_phrase_passes_only_when_asked_for_or_of_another_lesson(args, today, block, written):
    assert _phrase(_three(), 4, block, today, **args).written is written


def test_a_dropped_phrase_does_not_count_toward_the_cap():
    text = _three()
    dropped = _write(WORDS, text, op="drop", id="W2", measure="the learner asked to remove it")
    assert dropped.written
    assert _phrase(dropped.text, 4).written


def test_a_call_review_word_is_never_capped_and_never_counts_toward_a_lesson():
    text = _three()
    call = write_learner_record(TEMPLATE, WORDS, text, "", {"op": "add", "word": "phrase call", "block": "B1"},
                                today=DAY, blocks_text=TOPICS, origin="call")
    assert call.written and call.line is not None and call.line.endswith(" · B1 · call")
    first_call = write_learner_record(TEMPLATE, WORDS, "", "", {"op": "add", "word": "phrase call", "block": "B1"},
                                      today=DAY, blocks_text=TOPICS, origin="call")
    after_call = _three(first_call.text)                    # three lesson phrases still fit beside the call's word
    assert len(read_registry(after_call, WORDS)) == 4 and not _phrase(after_call, 4).written


def test_a_lesson_word_carries_origin_lesson_and_the_model_cannot_set_origin():
    out = _phrase("", 1)
    assert out.written and out.line is not None and out.line.endswith(" · B1 · lesson")
    forced = _write(WORDS, "", op="add", word="phrase two", origin="call")
    assert not forced.written and "origin is not a field of word" in forced.message


def test_an_unknown_block_is_refused_and_a_word_without_a_block_is_never_capped():
    unknown = _phrase("", 1, "B9")
    assert not unknown.written and unknown.message == (
        "Tool note: nothing was written: B9 is not a block of topics.md; add the block first, or leave block out for a "
        "word that belongs to no lesson.")
    no_topics = write_learner_record(TEMPLATE, WORDS, "", "", {"op": "add", "word": "phrase one", "block": "B1"},
                                     today=DAY)
    assert not no_topics.written and "B1 is not a block of topics.md" in no_topics.message
    text = _three()
    loose = _write(WORDS, text, op="add", word="phrase loose")
    assert loose.written and loose.line is not None and loose.line.endswith(" · - · lesson")


def test_asked_for_more_belongs_to_a_word_add_only():
    text = _three()
    update = _write(WORDS, text, op="update", id="W1", meaning="meaning one", asked_for_more=True)
    assert not update.written and "asked_for_more belongs to the add of a word" in update.message
    journal = _write(JOURNAL, "", op="add", about="lesson", entry="three phrases of block one", asked_for_more=True)
    assert not journal.written and "asked_for_more is not a field of journal" in journal.message


def test_a_block_is_added_open_updated_by_id_and_never_twice():
    added = _write(BLOCKS, "", op="add", kind="block", topic="Topic one", name="Block one")
    assert added.written and added.line == "B1 · Topic one · Block one · open"
    again = _write(BLOCKS, added.text, op="add", topic=" topic  one", name="block one")
    assert not again.written and "this block is already B1 in topics.md" in again.message
    nameless = _write(BLOCKS, added.text, op="add", topic="Topic one")
    assert not nameless.written and "add of a block needs its topic and its name" in nameless.message
    complete = _write(BLOCKS, added.text, op="update", id="B1", plan="complete")
    assert complete.written and complete.line == "B1 · Topic one · Block one · complete"
    wrong = _write(BLOCKS, added.text, op="update", id="B1", plan="mastered")
    assert not wrong.written


def test_topic_map_shows_each_topic_its_blocks_with_computed_status_and_the_latest_lesson():
    from datetime import datetime, timezone

    from src.domain.learner_record_write import topic_map_result
    from src.domain.learning_session import new_session
    text = _three()
    text = _write(WORDS, text, op="update", id="W1", result="pass").text
    topics = TOPICS + "B3 · Topic two · Block three · dropped\n"
    # the lesson of B1 is open: its session is open on the record (the session record is the one source, design §4.3)
    lesson = new_session("lesson", "", [], "B1", datetime(2026, 3, 2, 18, 0, tzinfo=timezone.utc))
    assert topic_map_result(WORDS, text, BLOCKS, topics, DAY, lesson) == "\n".join([
        "Tool note: 2 topics.",
        "Topic one:",
        "B1 Block one · in progress · 0/3 hold · plan open",
        "B2 Block two · not started · 0/0 hold · plan open",
        "Topic two:",
        "B3 Block three · dropped · 0/0 hold · plan dropped",
        "latest lesson: B1 on 2026-03-02: W1 phrase 1 (answered today); W2 phrase 2 (due today); W3 phrase 3 (due today)",
    ])
    # held = recalled on two later days after the lesson (owner, Q2): the next day's pass (step 2) is one pause only
    once = _write(WORDS, text, today=DAY + timedelta(days=1), op="update", id="W1", result="pass").text   # step 2
    later = topic_map_result(WORDS, once, BLOCKS, TOPICS, DAY + timedelta(days=2)).splitlines()
    assert later[2] == "B1 Block one · in progress · 0/3 hold · plan open"
    assert later[-1].endswith("W1 phrase 1 (not due); W2 phrase 2 (due today); W3 phrase 3 (due today)")
    held = _write(WORDS, once, today=DAY + timedelta(days=5), op="update", id="W1", result="pass").text   # step 3
    assert _clock(held, "W1").step == 3
    after = topic_map_result(WORDS, held, BLOCKS, TOPICS, DAY + timedelta(days=5)).splitlines()
    assert after[2] == "B1 Block one · in progress · 1/3 hold · plan open"
    assert topic_map_result(WORDS, "", BLOCKS, "", DAY) == "Tool note: 0 topics.\nlatest lesson: none yet"


# --- send_sheet: the phrase sheet code renders, and the lesson's journal row code writes ------------------------------

def _sheet(text: str, **args):
    from src.domain.learner_record_write import send_sheet_result
    return send_sheet_result(WORDS, text, BLOCKS, TOPICS, args, DAY)


@pytest.mark.parametrize("args, note", [
    ({"scope": "everything"}, "Tool note: no sheet was attached: send_sheet takes scope: lesson, block, topic or ids."),
    ({"scope": "block"}, "Tool note: no sheet was attached: scope block names the block in block, by its id."),
    ({"scope": "block", "block": "B9"},
     "Tool note: no sheet was attached: B9 is not a block of topics.md; topic_map lists the blocks."),
    ({"scope": "lesson", "block": "B9"},
     "Tool note: no sheet was attached: B9 is not a block of topics.md; topic_map lists the blocks."),
    ({"scope": "topic", "topic": "Topic nine"},
     "Tool note: no sheet was attached: Topic nine is not a topic of topics.md; topic_map lists the topics."),
    ({"scope": "ids"}, "Tool note: no sheet was attached: scope ids names the words in ids, by their ids."),
    ({"scope": "ids", "ids": ["W1", "W9"]}, "Tool note: no sheet was attached: W9 is not a word of words.md."),
    ({"scope": "block", "block": "B2"},
     "Tool note: no phrase matches, so no sheet was attached; there is nothing to send again, so tell the learner there "
     "are no phrases to send."),
])
def test_a_sheet_that_names_nothing_it_can_send_attaches_nothing_and_says_why(args, note):
    assert _sheet(_three(), **args) == (note, None)


def test_with_no_phrase_at_all_a_lesson_sheet_attaches_nothing():
    from src.domain.learner_record_texts import SHEET_EMPTY
    assert _sheet("", scope="lesson") == (SHEET_EMPTY, None)


def test_a_sent_sheet_tells_the_model_it_is_attached_and_that_a_lesson_sheet_closed_the_lesson():
    text = _three()
    note, sheet = _sheet(text, scope="lesson")
    assert sheet is not None and sheet.lesson is not None
    assert note == ('Tool note: the sheet "Topic one · Block one · 2026-03-02" with 3 phrases is attached to your reply '
                    "as a file. Do not list its phrases again in the reply. The lesson of B1 on 2026-03-02 is closed, "
                    "and code wrote its journal row.")
    block_note, block = _sheet(text, scope="block", block="b01")                       # the id as the model spells it
    assert block is not None and block.lesson is None and block_note.endswith("Do not list its phrases again in the reply.")
    by_topic = _sheet(text, scope="topic", topic=" topic  ONE ")[1]                    # case and spaces ignored
    assert by_topic is not None and len(by_topic.phrases) == 3
    by_ids = _sheet(text, scope="ids", ids="W1, w3")[1]                                # one text of ids reads too
    assert by_ids is not None and [p.record_id for p in by_ids.phrases] == ["W1", "W3"]


def test_the_lesson_row_is_code_written_about_lesson_naming_the_block_and_the_phrases_and_never_twice():
    from src.domain.learner_record_write import lesson_row
    _, sheet = _sheet(_three(), scope="lesson")
    assert sheet is not None
    row = lesson_row(TEMPLATE, JOURNAL, "", "", sheet, BLOCKS, TOPICS, DAY)
    assert row is not None and row.written and row.line == (
        f"J1 · {DAY.isoformat()} · lesson · lesson of B1 Block one on 2026-03-02 closed, its sheet sent: "
        "W1 phrase 1; W2 phrase 2; W3 phrase 3")
    assert lesson_row(TEMPLATE, JOURNAL, row.text, "", sheet, BLOCKS, TOPICS, DAY + timedelta(days=1)) is None
    _, block = _sheet(_three(), scope="block", block="B1")
    assert block is not None and lesson_row(TEMPLATE, JOURNAL, "", "", block, BLOCKS, TOPICS, DAY) is None


def test_a_model_written_lesson_row_is_refused_and_the_code_row_is_written():
    from src.domain.learner_record_texts import REASON_LESSON_ROW_IS_CODES
    from src.domain.learner_record_write import lesson_row
    forged = _write(JOURNAL, "", op="add", about="lesson", entry="lesson of B1 on 2026-03-02 closed, its sheet sent")
    assert not forged.written and forged.message == f"Tool note: nothing was written: {REASON_LESSON_ROW_IS_CODES}."
    assert "row about note" in REASON_LESSON_ROW_IS_CODES
    note = _write(JOURNAL, "", op="add", about="note", entry="lesson of B1 on 2026-03-02 closed, its sheet sent")
    assert note.written                                                                 # the refusal's way is open
    _, sheet = _sheet(_three(), scope="lesson")
    assert sheet is not None
    row = lesson_row(TEMPLATE, JOURNAL, "", "", sheet, BLOCKS, TOPICS, DAY)
    assert row is not None and row.written and "its sheet sent" in row.text
    assert lesson_row(TEMPLATE, JOURNAL, row.text, "", sheet, BLOCKS, TOPICS, DAY) is None   # the same row twice: none


def test_nothing_to_send_says_there_is_nothing_to_send_again():
    from src.domain.learner_record_texts import SHEET_EMPTY
    assert _sheet(_three(), scope="block", block="B2") == (SHEET_EMPTY, None)
    assert "nothing to send again" in SHEET_EMPTY


def test_only_the_call_review_run_adds_a_calls_word():
    from src.domain.learner_record_write import word_origin_for
    from src.domain.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN

    assert word_origin_for(TUTOR_CALL_RUN_ORIGIN) == "call"
    for origin in ("chat", "background:execute_reminder", "background:unknown", ""):
        assert word_origin_for(origin) == "lesson"


# --- the session record is the one source of "a lesson is open" ----------------------------------------------------------

def test_topic_map_shows_a_lesson_open_only_while_the_open_session_is_that_blocks_lesson():
    from datetime import datetime, timezone

    from src.domain.learning_session import new_session
    from src.domain.learner_record_write import topic_map_result
    text = ""
    for n in (1, 2):
        out = write_learner_record(TEMPLATE, WORDS, text, "", {"op": "add", "word": f"phrase {n}", "block": "B1"},
                                   today=DAY, blocks_text="B1 · Topic one · Block one · open\n")
        assert out.written, out.message
        text = out.text
    started = datetime(2026, 3, 2, 18, 0, tzinfo=timezone.utc)
    last = lambda session: topic_map_result(WORDS, text, BLOCKS, "B1 · Topic one · Block one · open\n", DAY,  # noqa: E731
                                            session).splitlines()[-1]
    assert "(closed" not in last(new_session("lesson", "", [], "B1", started))
    for other in (None, new_session("lesson", "", [], "B2", started), new_session("a check", "w", ["s"], "B1", started)):
        assert "(closed)" in last(other)


def test_only_an_add_of_a_lesson_phrase_with_its_block_names_a_lesson_to_open():
    from src.domain.learner_record_write import lesson_block_added
    add = {"op": "add", "word": "phrase", "block": "b1"}
    assert lesson_block_added(WORDS, add, "lesson") == "B1"
    assert lesson_block_added(WORDS, add, "call") == ""                       # a call review's phrase joins no lesson
    assert lesson_block_added(WORDS, {**add, "block": ""}, "lesson") == ""    # a word from the learner's life
    assert lesson_block_added(WORDS, {**add, "op": "update"}, "lesson") == ""
    assert lesson_block_added(JOURNAL, add, "lesson") == ""


def test_a_code_row_about_lesson_is_written_by_the_code_path_only():
    from src.domain.learner_record_write import code_journal_row
    row = code_journal_row(TEMPLATE, JOURNAL, "", "", "lesson", "lesson of B1 Block one on 2026-03-02 closed by code: "
                           "no step for 7 days", DAY)
    assert row.written and "closed by code" in row.text
    forged = _write(JOURNAL, "", op="add", about="lesson", entry="lesson of B1 closed by code")
    assert not forged.written


def test_dated_entries_split_only_where_a_day_follows_the_join():
    from src.domain.learner_record_write import dated_entries
    assert dated_entries("2026-12-01 slow pace; with pauses; 2026-12-10 normal pace") == (
        "2026-12-01 slow pace; with pauses", "2026-12-10 normal pace")
    assert dated_entries("") == ()
