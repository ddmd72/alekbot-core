"""The marks of a sent call (COACHING_PLATFORM_RFC §5.6.2; `call_marks.py`): the talk taken from the kept file, the answer
read whole or refused, and the marks as the review's task and header carry them. The talk is invented."""
import json
from datetime import datetime, timezone

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_marks import (ASKED_MAX, MARKS_MAX_BYTES, READ_WAITS_S, TRIES, Mark, answers_of,
                                                           marks_from, marks_in_review, marks_sent, numbered_talk, read_marks,
                                                           replies_of)
from src.domain.coaching_types.learning.call_pace import CallPaces, PaceTold, with_pace, with_paces
from src.domain.coaching_types.learning.call_reading_texts import RESPONSE_SCHEMA, call_reading_instruction
from src.domain.coaching_types.learning.kept_call import CallTask, learner_lines, with_task
from src.domain.coaching_types.learning.tutor_call_review_texts import with_must_say
from src.domain.coaching_types.learning.vocabulary import NOT_FOLLOWED
from src.domain.voice_pace import VoicePace
from tests.support.shipped_coaching_types import shipped_descriptors

NOW = datetime(2027, 3, 8, 18, 0, tzinfo=timezone.utc)
ENTRIES = (
    CallTextEntry("", "Ferretería El Tornillo Feliz, buenas tardes. ¿Qué le pasa a la llave?"),
    CallTextEntry("No entiendo", "La llave. ¿No gira?", above=("[Call page: toy line]",)),
    CallTextEntry("No gira", "> ¿Se la cambio", interrupted=True),
    CallTextEntry("No entiendo", "Una llave nueva, ¿la quiere?", lelik=True),
    CallTextEntry("¿Me la cambia?", "Claro."),
)


def kept(entries=ENTRIES):
    """The file as a send keeps it, with every part code writes under the talk."""
    text = render_call_text_file("Toy call", NOW, 60, "Toy summary", entries)
    text = with_pace(with_paces(text, CallPaces(VoicePace.SLOW, ())), PaceTold("Toy pace words", None))
    return with_must_say(with_task(text, CallTask("Toy secret task", SittingLine("plan-1", 1, "u1", 1, "u1:l1"))), ())


def entry(n=1, **changed):
    return {"n": n, "followed": "yes", "helped": "nothing", "said": "alone", "mistakes": [], **changed}


def test_the_reader_is_given_the_talk_numbered_and_nothing_code_wrote():
    assert numbered_talk(kept()).split("\n") == [
        "TUTOR: Ferretería El Tornillo Feliz, buenas tardes. ¿Qué le pasa a la llave?",
        "LEARNER 1: No entiendo", "TUTOR: La llave. ¿No gira?", "LEARNER 2: No gira", "TUTOR: > ¿Se la cambio …",
        "LEARNER 3: No entiendo", "TUTOR: Una llave nueva, ¿la quiere?", "LEARNER 4: ¿Me la cambia?", "TUTOR: Claro."]


def test_each_answer_has_its_place_among_the_learners_lines_and_what_was_said_before_it():
    found, lines = answers_of(kept()), learner_lines(kept())
    assert [(a.number, lines[a.start:a.end]) for a in found] == [
        (1, "No entiendo"), (2, "No gira"), (3, "No entiendo"), (4, "¿Me la cambia?")]
    assert [a.asked for a in found] == [ENTRIES[0].text, "La llave. ¿No gira?", "> ¿Se la cambio …", "Una llave nueva, ¿la quiere?"]
    assert answers_of(kept((CallTextEntry("", "Hola."),))) == () and answers_of("") == ()


def test_an_answer_the_reader_left_out_cannot_be_told_and_what_helped_belongs_to_one_not_followed():
    data = {"answers": [entry(3, followed="no", helped="simpler", said="nothing"),
                        entry(1, followed="after_help", helped="repeated", mistakes=[["no  giro", "no gira"]])]}
    assert read_marks(data, 4) == (
        Mark(1, "after_help", "alone", (("no giro", "no gira"),)), Mark(2, "cannot_tell"),
        Mark(3, "no", "nothing", (), "simpler"), Mark(4, "cannot_tell"))


@pytest.mark.parametrize("data", [
    [], {}, {"answers": {}}, {"answers": [], "note": "toy"}, {"answers": []},       # nothing marked is no reading
    {"answers": ["1"]}, {"answers": [entry(1), entry(1)]}, {"answers": [entry(0)]}, {"answers": [entry(5)]},
    {"answers": [entry("1")]}, {"answers": [entry(True)]}, {"answers": [entry(extra="toy")]},
    {"answers": [{k: v for k, v in entry().items() if k != "helped"}]},
    {"answers": [entry(followed="maybe")]}, {"answers": [entry(helped=None)]}, {"answers": [entry(said="loudly")]},
    {"answers": [entry(followed=None)]},
    {"answers": [entry(mistakes=None)]}, {"answers": [entry(mistakes=[["toy"]])]}, {"answers": [entry(mistakes=[["toy", 1]])]},
    {"answers": [entry(1), entry(2, said="toy")]},                                 # one bad entry refuses the whole
])
def test_an_answer_that_is_not_the_shape_is_refused_whole(data):
    with pytest.raises(ValueError):
        read_marks(data, 4)


def test_the_refusal_repeats_no_word_of_the_learners():
    with pytest.raises(ValueError) as refused:
        read_marks({"answers": [entry(mistakes=[["toy-secret"]])]}, 1)
    assert "toy-secret" not in str(refused.value) and "entry 1" in str(refused.value)


def test_the_instruction_names_the_courses_language_and_the_values_that_are_read():
    text = call_reading_instruction(" Spanish ")
    assert text.startswith("A learner of Spanish has had a voice call") and "{" + '"answers"' in text and "{{" not in text
    fields = RESPONSE_SCHEMA["properties"]["answers"]["items"]["properties"]
    assert set(fields) == set(entry()) and all(value in text for spec in fields.values() for value in spec.get("enum", ()))
    assert "A form the tutor had said before in this call is no mistake of the learner's." in text
    assert call_reading_instruction("").startswith("A learner of a language has")


def test_the_marks_travel_with_the_task_and_too_many_of_them_stay_behind():
    marks = read_marks({"answers": [entry(1, followed="no", helped="nothing", mistakes=[["giró", "gira"]])]}, 2)
    sent = marks_sent(marks)
    assert marks_from(json.loads(json.dumps(sent))) == marks
    many = tuple(Mark(n, "yes", "alone", (("toy " * 10, "toy " * 10),)) for n in range(1, 900))
    assert len(json.dumps([m.mistakes for m in many])) > MARKS_MAX_BYTES and marks_sent(many) == []


@pytest.mark.parametrize("value", [None, "toy", {}, [1], [[1, "no", "alone", []]], [["1", "no", "alone", [], ""]],
                                   [[1, "toy", "alone", [], ""]], [[1, "no", "toy", [], ""]], [[1, "no", "alone", "toy", ""]],
                                   [[1, "no", "alone", [], "toy"]]])
def test_marks_that_do_not_read_are_none(value):
    assert marks_from(value) == ()


def test_the_review_reads_each_mark_by_its_number_and_the_beginning_of_the_line():
    marks = read_marks({"answers": [entry(1, followed="no", helped="simpler", said="nothing"),
                                    entry(2, mistakes=[["no giro", "no gira"]])]}, 4)
    header = marks_in_review(marks, kept())
    assert '1 "No entiendo": not followed, what helped after it: simpler, said nothing' in header
    assert '2 "No gira": followed, said alone, mistake "no giro", right "no gira"' in header
    assert '3 "No entiendo": cannot tell whether they followed' in header
    assert "may be wrong" in header and "put on record by code" in header
    assert marks_in_review((), kept()) == "" and "Toy secret task" not in header


def test_the_fields_of_the_record_hold_what_code_writes():
    [learning] = [d for d in shipped_descriptors() if d.vocabulary.evidence_kind(NOT_FOLLOWED) is not None]
    kind = learning.vocabulary.evidence_kind(NOT_FOLLOWED)
    fields = {spec.name: spec for spec in kind.fields}
    assert kind.by_code and tuple(kind.sources) == ("file_quote",) and fields["asked"].maximum == ASKED_MAX
    helped = RESPONSE_SCHEMA["properties"]["answers"]["items"]["properties"]["helped"]["enum"]
    assert list(fields["helped"].values) == helped
    assert TRIES == len(READ_WAITS_S) + 1 and max(READ_WAITS_S) < 30 * 24 * 3600


def test_what_lelik_said_stands_under_the_answer_before_it():
    opening, *after = replies_of(kept())
    assert opening == ENTRIES[0].text and len(after) == len(answers_of(kept()))
    assert ["La llave. ¿No gira?" in after[0], "Una llave nueva" in after[2], after[3]] == [True, True, "Claro."]
    assert replies_of(kept((CallTextEntry("", "Hola."),))) == ("Hola.",)
