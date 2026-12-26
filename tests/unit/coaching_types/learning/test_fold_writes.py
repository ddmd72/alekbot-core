"""What the fold of a course may write and what it is refused (`domain/coaching_types/learning/fold_writes.py`,
COACHING_PLATFORM_RFC §5.7). A record nobody saw being written is believed for weeks, so every refusal has its case."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.records import EvidenceSource
from src.domain.coaching_types.learning.fold_writes import ALREADY, HEARD_A_DAY, Observation, Refusal, WordRecord, judged
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from tests.support.fold_talk_kit import THINGS, evidence, item, row, talk
from tests.support.learning_kit import DAY, word

BEFORE = DAY - timedelta(days=1)
SAY = row(word("W1", text="toy uno"))
HEAR = row(word("W2", text="what is toy"), use="recognise", meaning="meaning two; other sense (remark)")
ROWS = (SAY, HEAR)


def _judged(of, number, kind, quote, rows=ROWS, **fields):
    return judged(item(of, number, kind, quote, **fields), rows, THINGS)


def _said(of, number, quote, result="pass", word_="W1", rows=ROWS):
    return _judged(of, number, "result", quote, rows, word=word_, result=result)


# ----------------------------------------------------------------------------- a phrase to say


def test_a_phrase_written_unasked_passes_on_the_day_of_its_message():
    assert _said(talk(("I have Toy Uno here", "Good.")), 1, "Toy Uno") == WordRecord(
        {"kind": "word", "op": "update", "id": "W1", "result": "pass"})
    assert isinstance(_said(talk(("toy uno", "Good.")), 1, "toy uno", word_="w1"), WordRecord)


@pytest.mark.parametrize("turns, number, quote, why", [
    ([("hi", "Say toy uno."), ("toy uno", "Good.")], 2, "toy uno", Refusal.SHOWN),
    ([("", "Today: TÓY UNO"), ("toy uno", "Good.")], 2, "toy uno", Refusal.SHOWN),              # the day's message
    ([("", "toy uno", BEFORE), ("toy uno", "Good.")], 2, "toy uno", Refusal.SHOWN),             # last evening's, replied to
    ([("toy uno", "Hm."), ("toy uno", "Good.")], 2, "toy uno", Refusal.NOT_FIRST),
    ([("toy un", "Good.")], 1, "toy un", Refusal.NOT_IN_QUOTE),
    ([("I have toy uno", "Good.")], 1, "I have", Refusal.NOT_IN_QUOTE)])
def test_a_pass_of_a_phrase_to_say_is_refused(turns, number, quote, why):
    assert _said(talk(*turns), number, quote) is why


def test_a_miss_is_written_when_the_phrase_is_named_afterwards():
    missed = WordRecord({"kind": "word", "op": "update", "id": "W1", "result": "fail"})
    assert _said(talk(("no idea", "It is toy uno.")), 1, "no idea", "fail") == missed
    assert _said(talk(("no idea", "Think of a box."), ("toy uno!", "Yes.")), 1, "no idea", "fail") == missed


@pytest.mark.parametrize("turns, number, quote, why", [
    ([("no idea", "Never mind.")], 1, "no idea", Refusal.NOT_ASKED),
    ([("no idea", "Never mind.", BEFORE), ("hi", "toy uno")], 1, "no idea", Refusal.NOT_ASKED),    # named on another day
    ([("no idea, toy uno?", "Yes, toy uno.")], 1, "no idea", Refusal.HOLDS_IT),
    ([("toy uno", "Good."), ("no idea", "It is toy uno.")], 2, "no idea", Refusal.NOT_FIRST)])
def test_a_miss_of_a_phrase_to_say_is_refused(turns, number, quote, why):
    assert _said(talk(*turns), number, quote, "fail") is why


# ----------------------------------------------------------------------------- a phrase to recognise


ASKED = ("hello", "What is toy?")


@pytest.mark.parametrize("result", ["pass", "fail"])
def test_a_phrase_to_recognise_is_judged_by_the_reply_to_its_first_meeting(result):
    done = _said(talk(ASKED, ("a small box", "Yes.")), 2, "a small box", result, "W2")
    assert done == WordRecord({"kind": "word", "op": "update", "id": "W2", "result": result})


@pytest.mark.parametrize("turns, result, why", [
    ([("hello", "Tell me more."), ("a small box", "Yes.")], "pass", Refusal.NOT_MET),
    ([("a small box", "What is toy?")], "pass", Refusal.NOT_MET),                                   # nothing before it
    ([ASKED, ("hm", "Again: what is toy?"), ("a small box", "Yes.")], "pass", Refusal.NOT_FIRST),
    ([ASKED, ("hm", "Again: what is toy?"), ("a small box", "Yes.")], "fail", Refusal.NOT_FIRST),
    ([("hello", "What is toy? (Meaning two.)"), ("a small box", "Yes.")], "pass", Refusal.MEANING_SHOWN),
    ([("hi", "Other sense, that is."), ASKED, ("a small box", "Yes.")], "pass", Refusal.MEANING_SHOWN),
    ([ASKED, ("what is toy", "Yes.")], "pass", Refusal.SAID_BACK)])
def test_a_result_of_a_phrase_to_recognise_is_refused(turns, result, why):
    of = talk(*turns)
    assert _said(of, len(of.turns), of.turns[-1].words, result, "W2") is why


def test_a_phrase_with_no_meaning_kept_cannot_pass():
    bare = row(word("W2", text="what is toy"), use="recognise")
    assert _said(talk(ASKED, ("a small box", "")), 2, "a small box", "pass", "W2", (bare,)) is Refusal.NO_MEANING


# ----------------------------------------------------------------------------- what holds for every result


@pytest.mark.parametrize("line, why", [
    (word("W1", text="toy uno", added=DAY), Refusal.ADDED_THAT_DAY),
    (word("W1", text="toy uno", history=(HistoryEntry(DAY, WordResult.FAIL),)), Refusal.ANSWERED),
    (word("W1", text="toy uno", history=(HistoryEntry(DAY + timedelta(days=1), WordResult.PASS),)), Refusal.ANSWERED),
    (word("W1", text="toy uno", history=(HistoryEntry(DAY, WordResult.PASS),)), ALREADY),
    (word("W1", text="toy uno", dropped=BEFORE), Refusal.NO_WORD),
    (word("W9", text="toy uno"), Refusal.NO_WORD)])
def test_a_phrase_takes_one_result_a_day_and_none_on_the_day_it_was_given(line, why):
    assert _said(talk(("toy uno", "Good.")), 1, "toy uno", rows=(row(line),)) is why


@pytest.mark.parametrize("since, turns, number, seen", [
    (DAY, [("hi", "Hello."), ("toy uno", "Good.")], 2, False),              # an earlier fold of the same day
    (BEFORE, [("toy uno", "Good.")], 1, False),                            # what it answers went with yesterday's
    (BEFORE, [("hi", "Hello."), ("toy uno", "Good.")], 2, True)])
def test_nothing_passes_or_fails_where_what_had_been_shown_is_not_known(since, turns, number, seen):
    done = _said(talk(*turns, since=since), number, "toy uno")
    assert isinstance(done, WordRecord) if seen else done is Refusal.DAY_NOT_SEEN
    for kind, fields in (("verdict", {"item": "T1", "verdict": "right"}), ("sample", {"help": "alone"})):
        done = _judged(talk(*turns, since=since), number, kind, "toy uno", **fields)
        assert isinstance(done, Observation) if seen else done is Refusal.DAY_NOT_SEEN
    unseen = talk(("no idea", "It is toy uno."), since=DAY)
    assert _said(unseen, 1, "no idea", "fail") is Refusal.DAY_NOT_SEEN


@pytest.mark.parametrize("kind, fields, why", [
    ("result", {"word": "W1", "result": "maybe"}, Refusal.FIELDS), ("result", {"result": "pass"}, Refusal.FIELDS),
    ("verdict", {"item": "T1"}, Refusal.FIELDS), ("verdict", {"verdict": "right"}, Refusal.FIELDS),
    ("sample", {}, Refusal.FIELDS), ("sample", {"help": "not_done"}, Refusal.FIELDS), ("error", {}, Refusal.FIELDS),
    ("verdict", {"item": "T1", "verdict": "right", "skill": "speaking"}, Refusal.FIELDS),
    ("verdict", {"item": ["T1"], "verdict": "right"}, Refusal.FIELDS),
    ("verdict", {"item": "ZZ1", "verdict": "wrong"}, Refusal.UNKNOWN_ID),
    ("error", {"mistake": "TX9"}, Refusal.UNKNOWN_ID), ("error", {"mistake": "TX1", "item": "T9"}, Refusal.UNKNOWN_ID),
    ("can_do_attempt", {}, Refusal.KIND), ("", {}, Refusal.KIND)])
def test_an_item_that_does_not_read_is_refused(kind, fields, why):
    assert _judged(talk(("toy uno", "Good.")), 1, kind, "toy uno", **fields) is why


def test_a_verdict_may_name_an_item_the_pack_has_retired():
    """The course's own copy may still teach it."""
    assert next(i for pack in THINGS.packs for i in pack.items if i.id == "T2").retired
    done = _judged(talk(("toy uno", "Good.")), 1, "verdict", "toy uno", item="T2", verdict="right")
    assert isinstance(done, Observation) and done.record["fields"]["item"] == "T2" and done.record["about"] == ["T2"]


@pytest.mark.parametrize("kind, fields", [
    ("result", {"word": "W1", "result": "pass"}), ("verdict", {"item": "T1", "verdict": "right"}),
    ("sample", {"help": "alone"}), ("error", {"mistake": "TX1"})])
def test_a_voice_note_proves_nothing(kind, fields):
    assert _judged(talk(("toy uno", "Good.", DAY, False)), 1, kind, "toy uno", **fields) is Refusal.NOT_TYPED


# ----------------------------------------------------------------------------- a phrase of the other side


def test_a_phrase_the_other_side_said_is_added_to_be_recognised():
    of = talk(("hi", 'He says: **"Which toy is it?"** Answer him.'))
    assert _judged(of, 1, "heard", '**"Which toy is it?"**', meaning="meaning three") == WordRecord(
        {"kind": "word", "op": "add", "word": "Which toy is it?", "meaning": "meaning three", "use": "recognise"})


@pytest.mark.parametrize("quote, fields, why", [
    ("Which toy", {}, Refusal.FIELDS), ("Which toy", {"meaning": "which toy"}, Refusal.FIELDS),
    ("«»", {"meaning": "m"}, Refusal.NO_PHRASE), ("one\ntwo", {"meaning": "m"}, Refusal.NO_PHRASE),
    ("a **b** c", {"meaning": "m"}, Refusal.NO_PHRASE), (" ".join(["toy"] * 16), {"meaning": "m"}, Refusal.NO_PHRASE),
    ("Toy uno!", {"meaning": "m"}, Refusal.KEPT), ("What is toy", {"meaning": "m"}, Refusal.KEPT)])
def test_what_is_no_new_phrase_is_not_added(quote, fields, why):
    assert _judged(talk(("hi", quote)), 1, "heard", quote, **fields) is why


def test_a_day_takes_three_phrases_to_recognise_whoever_added_them():
    held = [row(word(f"W{n}", added=DAY), use="recognise") for n in range(HEARD_A_DAY)]
    of = talk(("hi", "Which toy?"))
    assert _judged(of, 1, "heard", "Which toy?", held, meaning="m") is Refusal.DAY_FULL
    assert isinstance(_judged(of, 1, "heard", "Which toy?", held[1:], meaning="m"), WordRecord)
    said = [row(word(f"W{n}", added=DAY)) for n in range(HEARD_A_DAY)]
    assert isinstance(_judged(of, 1, "heard", "Which toy?", said, meaning="m"), WordRecord)
    again = [*held, row(word("W8", text="Which toy?", added=DAY), use="recognise")]
    assert _judged(of, 1, "heard", "Which toy?", again, meaning="m") is ALREADY


# ----------------------------------------------------------------------------- evidence


def test_a_verdict_a_sample_and_a_mistake_go_as_the_tutors_own_evidence():
    of = talk(("my own toy sentence", "Good."))
    common = {"op": "observe", "why": "toy reason"}
    assert _judged(of, 1, "verdict", "own toy", item="t1", verdict="right").record == {
        **common, "kind": "learning:verdict", "fields": {"item": "T1", "verdict": "right", "skill": "writing"},
        "about": ["T1"], "quote": "own toy"}
    assert _judged(of, 1, "sample", "own toy", help="alone").record == {
        **common, "kind": "learning:sample", "fields": {"help": "alone", "skill": "writing"}, "about": []}
    assert _judged(of, 1, "error", "toy", mistake="tx1").record == {
        **common, "kind": "learning:error", "fields": {"mistake": "TX1", "skill": "writing"}, "about": [], "quote": "toy"}


def test_words_read_that_day_prove_nothing_right():
    of = talk(("hi", "Write: this is my own toy."), ("this is my own toy, and a box", "Good."))
    right = {"item": "T1", "verdict": "right"}
    assert _judged(of, 2, "verdict", "my own toy", **right) is Refusal.SHOWN
    assert _judged(of, 2, "verdict", "is my own toy, and a", **right) is Refusal.SHOWN      # stretched over words of theirs
    assert isinstance(_judged(of, 2, "verdict", "and a box", **right), Observation)
    assert isinstance(_judged(of, 2, "verdict", "my own toy", item="T1", verdict="wrong"), Observation)
    assert _judged(of, 2, "sample", "and a box", help="alone") is Refusal.SHOWN            # five of its eight words


@pytest.mark.parametrize("held, kind, quote, fields, why", [
    (("verdict", "toy uno", {"item": "T1", "verdict": "right"}), "verdict", "box", {"item": "T1", "verdict": "right"}, ALREADY),
    (("verdict", "toy uno", {"item": "T1", "verdict": "wrong"}), "verdict", "box", {"item": "T1", "verdict": "right"}, Refusal.STANDS),
    (("error", "toy uno", {"mistake": "TX1"}), "verdict", "uno", {"item": "T1", "verdict": "right"}, Refusal.STANDS),
    (("sample", "toy uno and a box", {"help": "with_help"}), "sample", "box", {"help": "alone"}, ALREADY),
    (("error", "toy uno", {"mistake": "TX1"}), "error", "uno", {"mistake": "TX1"}, ALREADY),
    (("error", "toy uno", {}), "error", "uno", {"mistake": "TX1"}, Refusal.STANDS),                  # kept without its id
    (("error", "not of this text", {}), "error", "uno", {"mistake": "TX1"}, Refusal.STANDS),          # its place is unknown
    (("verdict", "toy uno", {"item": "T1", "verdict": "right"}), "error", "uno", {"item": "T1"}, Refusal.STANDS)])
def test_what_the_record_says_of_a_message_stands(held, kind, quote, fields, why):
    of = talk(("toy uno and a box", "Good."), held={1: (evidence("ev-1", held[0], held[1], **held[2]),)})
    assert _judged(of, 1, kind, quote, **fields) is why


def test_another_place_of_the_same_message_is_another_mistake():
    of = talk(("toy uno and a box", "Good."), held={1: (evidence("ev-1", "error", "toy uno"),)})
    assert isinstance(_judged(of, 1, "error", "a box", mistake="TX1"), Observation)


# ----------------------------------------------------------------------------- what the talk does not show


RIGHT, ALONE = ("verdict", {"item": "T1", "verdict": "right"}), ("sample", {"help": "alone"})
SHEET = 'Tool call: learner_record({"records": [{"op": "send_sheet", "scope": "lesson"}]})\n\nTool result: sent'


@pytest.mark.parametrize("day, tools, sent", [
    (DAY, SHEET, True), (BEFORE, SHEET, True),                                   # replied to, of the evening before
    (DAY, SHEET.replace('"', '\\"'), True), (DAY, SHEET.replace("send_sheet", "due_today"), False)])
def test_a_phrase_that_may_have_been_on_a_sheet_they_were_sent_proves_nothing(day, tools, sent):
    of = talk(("hi", "What is toy?", day, True, tools), ("toy uno", "Good."))
    assert (_said(of, 2, "toy uno") is Refusal.SHOWN) is sent
    assert (_judged(of, 2, RIGHT[0], "toy uno", **RIGHT[1]) is Refusal.SHOWN) is sent
    assert (_judged(of, 2, ALONE[0], "toy uno", **ALONE[1]) is Refusal.SHOWN) is sent
    box = talk(("hi", "What is toy?", day, True, tools), ("a small box", "Good."))
    assert (_said(box, 2, "a small box", word_="W2") is Refusal.MEANING_SHOWN) is sent
    assert isinstance(_judged(box, 2, RIGHT[0], "a small box", **RIGHT[1]), Observation)      # words of no kept phrase


def _call(name, on=DAY):
    return replace(evidence("ev-7", "call_result", "spoken"),
                   source=EvidenceSource(kind="file_quote", file=f"projects/toy/calls/{name}"),
                   envelope=replace(evidence("ev-7", "call_result", "spoken").envelope, on=on))


@pytest.mark.parametrize("name, on, seen", [
    (f"call-{DAY}-0930-0a1b2c3d.md", DAY, False),                      # before their message of 10:01 in Berlin
    (f"call-{DAY}-1200-0a1b2c3d.md", DAY, True),                       # after it
    (f"call-{BEFORE}-0930-0a1b2c3d.md", BEFORE, True), ("toy.md", DAY, False)])
def test_what_was_said_in_a_call_earlier_that_day_is_not_known(name, on, seen):
    of = talk(("I have toy uno", "Good."), calls=(_call(name, on),))
    for done in (_said(of, 1, "toy uno"), _judged(of, 1, RIGHT[0], "toy uno", **RIGHT[1]),
                 _judged(of, 1, ALONE[0], "toy uno", **ALONE[1])):
        assert (done is Refusal.DAY_NOT_SEEN) is not seen
    assert isinstance(_judged(of, 1, "error", "toy uno", mistake="TX1"), Observation)


def test_an_answer_that_went_with_an_earlier_fold_is_missed_though_it_kept_an_older_turn():
    """The fold before kept turn 1 and took turn 2, which the message of the next day answers."""
    turns = (("hi", "Hello.", BEFORE), ("so", "Say toy uno.", BEFORE), ("toy uno", "Good."))
    assert _said(talk(*turns, since=BEFORE, gone=(2,)), 3, "toy uno") is Refusal.DAY_NOT_SEEN
    assert _said(talk(*turns, since=BEFORE, gone=(1,)), 3, "toy uno") is Refusal.SHOWN


@pytest.mark.parametrize("result, quote", [("pass", "toy uno"), ("fail", "no idea")])
def test_a_phrase_the_tutor_took_out_of_the_rounds_stays_out(result, quote):
    """A result ends a pause of the phrase, so one written later would undo what the tutor decided that evening."""
    parked = row(word("W1", text="toy uno", parked_until=DAY + timedelta(days=9)))
    assert _said(talk((quote, "It is toy uno.")), 1, quote, result, rows=(parked,)) is Refusal.NOT_ASKED_NOW


def test_a_short_phrase_shown_in_italics_was_shown():
    tiny = row(word("W1", text="toy"))
    assert _said(talk(("hi", "Say _toy_ now."), ("toy", "Good.")), 2, "toy", rows=(tiny,)) is Refusal.SHOWN


def test_a_mistake_kept_with_its_marks_and_one_quoted_without_are_of_the_same_words():
    of = talk(("_toy uno_ and a box", "Good."), held={1: (evidence("ev-1", "error", "_toy uno_", mistake="TX1"),)})
    assert _judged(of, 1, "error", "uno", mistake="TX1") is ALREADY
    assert isinstance(_judged(of, 1, "error", "a box", mistake="TX1"), Observation)


@pytest.mark.parametrize("quote, kept", [("\u00a1Toy phrase,", "Toy phrase"), ("Toy phrase:", "Toy phrase"), ("\u2014 Toy phrase", "Toy phrase"),
                                         ("\u00bfToy phrase?", "\u00bfToy phrase?"), ("\u00a1Toy phrase!", "\u00a1Toy phrase!"),
                                         ("Toy, a phrase.", "Toy, a phrase.")])
def test_a_phrase_out_of_a_longer_sentence_is_kept_without_what_the_cut_left(quote, kept):
    judgement = _judged(talk(("hi", f"{quote} and more of it")), 1, "heard", quote, meaning="toy meaning")
    assert isinstance(judgement, WordRecord) and judgement.args["word"] == kept


def test_a_mistake_kept_without_an_id_is_given_one_when_it_is_the_very_words():
    """Other words of the same message may hold another slip, so there the loose one is left to be named (`fold_amends.py`)."""
    loose = {1: (evidence("ev-4", "error", "toy uno here"),)}
    of = talk(("toy uno here", "Hm."), held=loose)
    given = _judged(of, 1, "error", "toy uno here", item="T1")
    assert given.record == {"op": "amend", "record": "ev-4", "why": "toy reason", "into": [{"fields": {"item": "T1"}}]}
    assert _judged(of, 1, "error", "toy uno", item="T1") is Refusal.STANDS
    twice = talk(("toy uno here", "Hm."), held={1: (*loose[1], evidence("ev-5", "error", "toy uno here"))})
    assert _judged(twice, 1, "error", "toy uno here", item="T1") is Refusal.STANDS
