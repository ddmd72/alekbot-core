"""The measures on a problem word and the direction a word is asked in, kept by code: `park`, `drop`, `reset` through
`learner_record` (`domain/learner_record_write.py`, `domain/word_schedule.py`), the dated `measure` entries, and the
direction `due_today` returns with each word."""
from datetime import date, timedelta

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import due_today_result, write_learner_record
from src.domain.project_registry import read_registry
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.word_schedule import (
    Direction,
    HistoryEntry,
    WordClock,
    WordResult,
    direction_for,
    due_today,
    DueWord,
    out_of_rounds,
)

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]


def _write(text: str, today: date = DAY, **args):
    return write_learner_record(TEMPLATE, WORDS, text, "", args, today=today)


def _fields(text: str, record_id: str = "W1") -> dict:
    record = next(r for r in read_registry(text, WORDS) if r.record_id == record_id)
    assert record.fields is not None
    return dict(record.fields)


def _ids(text: str, today: date) -> list:
    return [line.split(" · ")[0] for line in due_today_result(WORDS, text, today).splitlines()[1:]]


def _word_with_result(result: str = "fail") -> str:
    text = _write("", op="add", word="das Haus", use="say").text
    return _write(text, op="update", id="W1", result=result).text


def test_a_parked_word_is_out_of_rounds_until_its_day_and_back_on_it():
    text = _write("", op="add", word="das Haus").text
    until = DAY + timedelta(days=7)
    out = _write(text, op="park", id="W1", until=until.isoformat(), measure="pause; confused with der Haus")
    assert out.written and out.message.startswith(f"Tool note: parked W1 until {until.isoformat()}")
    fields = _fields(out.text)
    assert (fields["parked_until"], fields["due"]) == (until.isoformat(), until.isoformat())
    assert _ids(out.text, DAY) == [] and _ids(out.text, until - timedelta(days=1)) == []
    assert _ids(out.text, until) == ["W1"]


def test_a_park_must_end_after_today_and_names_its_day():
    text = _write("", op="add", word="das Haus").text
    assert "until" in _write(text, op="park", id="W1", measure="m").message
    for bad in (DAY.isoformat(), "soon", (DAY - timedelta(days=1)).isoformat()):
        out = _write(text, op="park", id="W1", until=bad, measure="m")
        assert not out.written and out.text == text


def test_a_dropped_word_never_returns_and_its_line_stays_marked():
    text = _write("", op="add", word="das Haus").text
    out = _write(text, op="drop", id="W1", measure="not needed: not in the learner's life now")
    assert out.written and _fields(out.text)["dropped"] == DAY.isoformat()
    for days in (0, 1, 30, 400):
        assert _ids(out.text, DAY + timedelta(days=days)) == []
    again = _write(out.text, today=DAY + timedelta(days=1), op="drop", id="W1", measure="m")
    assert not again.written
    for refused in (_write(out.text, op="park", id="W1", until=(DAY + timedelta(days=5)).isoformat(), measure="m"),
                    _write(out.text, op="reset", id="W1", measure="m"),
                    _write(out.text, today=DAY + timedelta(days=1), op="update", id="W1", result="pass")):
        assert not refused.written and "dropped" in refused.message


def test_a_reset_puts_the_word_on_the_first_step_due_tomorrow_and_keeps_its_history():
    text = _write("", op="add", word="das Haus").text
    for n in (0, 1, 5):   # each on the day it is due: steps 1, 2, 3
        text = _write(text, today=DAY + timedelta(days=n), op="update", id="W1", result="pass").text
    assert _fields(text)["step"] == "3"
    when = DAY + timedelta(days=6)
    out = _write(text, today=when, op="reset", id="W1", measure="back to the start")
    fields = _fields(out.text)
    assert (fields["step"], fields["due"], fields["recheck"], fields["lapses"]) == ("1", (when + timedelta(days=1)).isoformat(), "", "0")
    assert fields["history"] == _fields(text)["history"] and fields["added"] == _fields(text)["added"]
    assert _ids(out.text, when) == [] and _ids(out.text, when + timedelta(days=1)) == ["W1"]


def test_a_reset_clears_a_pending_recheck_and_a_parking():
    text = _word_with_result("fail")
    assert _fields(text)["recheck"] != ""
    out = _write(text, op="reset", id="W1", measure="m")
    assert (_fields(out.text)["recheck"], _fields(out.text)["parked_until"]) == ("", "")


def test_a_result_for_a_parked_word_ends_its_parking():
    text = _write("", op="add", word="das Haus").text
    until = DAY + timedelta(days=7)
    text = _write(text, op="park", id="W1", until=until.isoformat(), measure="m").text
    out = _write(text, today=until, op="update", id="W1", result="pass")
    assert out.written and _fields(out.text)["parked_until"] == ""


def test_a_park_keeps_a_pending_recheck_on_the_return_day():
    text = _word_with_result("fail")
    until = DAY + timedelta(days=5)
    out = _write(text, op="park", id="W1", until=until.isoformat(), measure="m")
    fields = _fields(out.text)
    assert fields["recheck"] == fields["due"] == until.isoformat()


def test_a_measure_is_recorded_dated_and_kept_after_the_earlier_ones():
    text = _write("", op="add", word="das Haus", measure="first hook").text
    assert _fields(text)["measure"] == f"{DAY.isoformat()} first hook"
    out = _write(text, op="update", id="W1", measure="picture: a house on a hill")
    assert _fields(out.text)["measure"] == f"{DAY.isoformat()} first hook; {DAY.isoformat()} picture: a house on a hill"
    later = DAY + timedelta(days=3)
    out = _write(out.text, today=later, op="reset", id="W1", measure="signal: failed again")
    assert _fields(out.text)["measure"].endswith(f"; {later.isoformat()} reset: signal: failed again")


def test_a_measure_sent_again_the_same_day_is_kept_once_and_a_new_day_or_text_still_adds_one():
    text = _write("", op="add", word="das Haus", measure="first hook").text
    hooked = _write(text, op="update", id="W1", measure="picture: a house on a hill").text
    again = _write(hooked, op="update", id="W1", measure="picture: a house on a hill")
    assert again.written and _fields(again.text)["measure"] == _fields(hooked)["measure"]
    reset = _write(hooked, op="reset", id="W1", measure="signal: failed again").text
    reset_again = _write(reset, op="reset", id="W1", measure="signal: failed again").text
    assert _fields(reset_again)["measure"] == _fields(reset)["measure"]
    later = DAY + timedelta(days=3)
    next_day = _write(hooked, today=later, op="update", id="W1", measure="picture: a house on a hill").text
    assert _fields(next_day)["measure"].endswith(f"; {later.isoformat()} picture: a house on a hill")
    other = _write(hooked, op="update", id="W1", measure="first hook again").text
    assert _fields(other)["measure"].endswith(f"; {DAY.isoformat()} first hook again")


def test_a_measure_operation_needs_its_measure_and_a_known_word():
    text = _write("", op="add", word="das Haus").text
    for op in ("drop", "reset"):
        out = _write(text, op=op, id="W1")
        assert not out.written and out.text == text
    assert not _write(text, op="drop", id="W9", measure="m").written
    assert not _write(text, op="drop", measure="m").written
    assert not _write(text, op="reset", id="W1", measure="m", result="pass").written
    assert not _write(text, op="reset", id="W1", measure="m", until=(DAY + timedelta(days=2)).isoformat()).written
    assert not _write(text, op="drop", id="W1", measure="x" * 241).written


@pytest.mark.parametrize("field", ["parked_until", "dropped", "step", "due"])
@pytest.mark.parametrize("op", ["park", "drop", "reset", "update"])
def test_the_model_cannot_set_a_code_field_through_the_new_operations(field, op):
    text = _write("", op="add", word="das Haus").text
    out = _write(text, op=op, id="W1", measure="m", until=(DAY + timedelta(days=2)).isoformat(), **{field: "2026-04-01"})
    assert not out.written and out.text == text and f"{field} is not a field of word" in out.message


def test_measure_operations_are_for_words_only():
    journal = TEMPLATE.ledgers_with_role(RegistryRole.JOURNAL)[0]
    out = write_learner_record(TEMPLATE, journal, "", "", {"op": "drop", "id": "J1", "measure": "m"}, today=DAY)
    assert not out.written


# --- direction --------------------------------------------------------------------------------------------------------

def _clock(*results: str) -> WordClock:
    history = tuple(HistoryEntry(DAY - timedelta(days=len(results) - n), WordResult(r)) for n, r in enumerate(results))
    return WordClock(added=DAY - timedelta(days=30), step=1, due=DAY, recheck=None, lapses=0, history=history)


@pytest.mark.parametrize("results, use, independent, expected", [
    ((), "say", False, Direction.WORD_TO_MEANING),
    (("pass",), "say", False, Direction.WORD_TO_MEANING),
    (("pass", "pass"), "say", False, Direction.BOTH_WAYS),
    (("pass", "fail", "pass"), "say", False, Direction.BOTH_WAYS),
    (("fail", "fail", "pass"), "say", False, Direction.WORD_TO_MEANING),
    (("pass", "pass", "pass", "pass"), "recognise", False, Direction.WORD_TO_MEANING),
    (("pass", "pass"), "", False, Direction.WORD_TO_MEANING),
    ((), "say", True, Direction.BOTH_WAYS),
    ((), "recognise", True, Direction.WORD_TO_MEANING),
])
def test_the_direction_follows_the_use_the_right_answers_and_the_stage(results, use, independent, expected):
    assert direction_for(_clock(*results), use, independent) is expected


def test_due_today_returns_each_word_with_its_direction():
    text = _write("", op="add", word="das Haus", use="say").text
    text = _write(text, op="add", word="die Tür", use="recognise").text
    for n in range(2):
        for wid in ("W1", "W2"):
            text = _write(text, today=DAY + timedelta(days=n), op="update", id=wid, result="pass").text
    answer = due_today_result(WORDS, text, DAY + timedelta(days=60))
    assert "W1 · das Haus · both ways" in answer and "W2 · die Tür · word to meaning" in answer
    assert "W1 · das Haus · both ways" in due_today_result(WORDS, text, DAY + timedelta(days=60), independent=True)
    fresh = _write("", op="add", word="der Tisch", use="say").text
    assert "W1 · der Tisch · word to meaning" in due_today_result(WORDS, fresh, DAY)
    assert "W1 · der Tisch · both ways" in due_today_result(WORDS, fresh, DAY, independent=True)


def test_a_word_is_out_of_rounds_while_parked_until_a_later_day_or_once_dropped():
    base = _clock()
    assert not out_of_rounds(base, DAY)
    parked = WordClock(**{**base.__dict__, "parked_until": DAY + timedelta(days=3)})
    assert out_of_rounds(parked, DAY) and out_of_rounds(parked, DAY + timedelta(days=2))
    assert not out_of_rounds(parked, DAY + timedelta(days=3)) and not out_of_rounds(parked, DAY + timedelta(days=9))
    dropped = WordClock(**{**base.__dict__, "dropped": DAY})
    assert all(out_of_rounds(dropped, DAY + timedelta(days=n)) for n in (-1, 0, 1, 500))


def test_the_domain_round_skips_a_parked_and_a_dropped_clock():
    base = _clock()
    words = [DueWord("W1", "a", base), DueWord("W2", "b", WordClock(**{**base.__dict__, "parked_until": DAY + timedelta(days=1)})),
             DueWord("W3", "c", WordClock(**{**base.__dict__, "dropped": DAY}))]
    now, later = due_today(words, DAY)
    assert [w.record_id for w in now] == ["W1"] and later == ()
