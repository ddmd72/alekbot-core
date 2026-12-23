"""The tutor call's block (`domain/coaching_types/learning/tutor_call_block.py`): today's must-say words from the clock,
the learner fields, the
data form. The files are written by the same tool that writes them in production."""
import json
import re
from datetime import date, timedelta

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.coaching_types.learning.learner_record_write import write_learner_record
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.coaching_types.learning.word_schedule import ROUND_CAP
from src.domain.coaching_types.learning.tutor_call_block import (
    TUTOR_BLOCK_FRAMING,
    TUTOR_BLOCK_NAME,
    LessonLists,
    MustSayWord,
    lesson_lists,
    must_say_words,
    new_phrases,
    open_topics,
    practise_words,
    render_course_block,
    render_tutor_block,
)

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]


def _write(ledger, text, today=DAY, **args):
    out = write_learner_record(TEMPLATE, ledger, text, "", args, today=today)
    assert out.written, out.message
    return out.text


def test_the_round_holds_the_due_words_the_learner_must_say_not_the_recognise_ones():
    text = _write(WORDS, "", op="add", word="das Haus", use="say")
    text = _write(WORDS, text, op="add", word="der Baum", use="recognise")
    text = _write(WORDS, text, op="add", word="die Katze", use="say")

    assert [w.word for w in must_say_words(WORDS, text, DAY)] == ["das Haus", "die Katze"]


def test_a_word_not_yet_due_is_not_in_the_round():
    text = _write(WORDS, "", op="add", word="das Haus", use="say")
    text = _write(WORDS, text, op="update", id="W1", result="pass")
    assert must_say_words(WORDS, text, DAY) == ()
    assert [w.word for w in must_say_words(WORDS, text, DAY + timedelta(days=40))] == ["das Haus"]


def test_the_block_carries_the_learner_fields_the_mode_and_the_words_as_quoted_values():
    # the learner fields are the caller's (empty until the call config's feed fills them, COACHING_PLATFORM_RFC §6.3 P5b2)
    learner = {"language": "German", "minutes_per_day": "20"}
    words = _write(WORDS, "", op="add", word='das "Haus"', meaning='the "house"', use="say")

    block = render_tutor_block(learner, "learning-practice", must_say_words(WORDS, words, DAY))

    assert 'language: "German"' in block and 'minutes_per_day: "20"' in block and 'mode: "learning-practice"' in block
    assert '{id: "W1", word: "das \\"Haus\\"", meaning: "the \\"house\\""}' in block


def test_no_learner_fields_and_no_words_still_give_an_empty_block():
    block = render_tutor_block({}, "", must_say_words(WORDS, "", DAY))
    assert 'language: ""' in block and "must_say_today: [\n    ]" in block


def test_the_framing_tells_the_call_that_its_results_come_from_the_conversation_the_learner_sends():
    block = render_tutor_block({}, "", ())

    # No step after the call reports on its own any more: the learner sends the conversation, the project judges it.
    assert block.startswith(TUTOR_BLOCK_FRAMING)
    assert "may send the whole conversation to the project" in TUTOR_BLOCK_FRAMING
    assert "separate step" not in TUTOR_BLOCK_FRAMING and "summary" not in TUTOR_BLOCK_FRAMING


def test_each_must_say_word_carries_its_meaning_and_no_rules_follow_the_data():
    words = _write(WORDS, "", op="add", word="das Haus", meaning="the house", use="say")

    block = render_tutor_block({}, "", must_say_words(WORDS, words, DAY))

    assert '{id: "W1", word: "das Haus", meaning: "the house"}' in block
    # How to run the lesson is the lesson role's (VOICE_PERSONA_LESSON_ES): the block ends with its data.
    assert block.endswith("\n    ]\n}")


def test_the_framing_judges_a_word_by_who_said_it_first_and_reads_an_empty_list_as_nothing_due():
    assert "whether the learner said it before you said it anywhere in this call" in TUTOR_BLOCK_FRAMING
    assert "An empty must_say_today is not a missing value: it means nothing is due today" in TUTOR_BLOCK_FRAMING
    assert "its record id and its meaning" in TUTOR_BLOCK_FRAMING


def _answered(*results):
    """A words file whose words (all `say`, one per result) were added and answered on DAY."""
    text = ""
    for index, result in enumerate(results, start=1):
        text = _write(WORDS, text, op="add", word=f"w{index}", meaning=f"m{index}", use="say")
        text = _write(WORDS, text, op="update", id=f"W{index}", result=result)
    return text


def test_practise_words_are_the_say_words_already_answered_today_fails_first_then_by_id():
    text = _answered("pass", "fail", "pass", "fail")

    found = practise_words(WORDS, text, DAY)

    assert [w.record_id for w in found] == ["W2", "W4", "W1", "W3"]
    assert found[0].meaning == "m2"


def test_practise_words_leave_out_recognise_dropped_and_not_answered_words():
    text = _write(WORDS, "", op="add", word="a", use="recognise")
    text = _write(WORDS, text, op="update", id="W1", result="pass")
    text = _write(WORDS, text, op="add", word="b", use="say")
    text = _write(WORDS, text, op="update", id="W2", result="pass")
    text = _write(WORDS, text, op="add", word="c", use="say")
    text = _write(WORDS, text, op="update", id="W3", result="pass")
    text = _write(WORDS, text, op="drop", id="W3", measure="not needed")
    text = _write(WORDS, text, op="add", word="d", use="say")  # added, not answered

    assert [w.word for w in practise_words(WORDS, text, DAY)] == ["b"]
    assert practise_words(WORDS, text, DAY + timedelta(days=1)) == ()


def test_practise_words_are_capped_at_a_round():
    text = _answered(*(["pass"] * (ROUND_CAP + 2)))
    assert len(practise_words(WORDS, text, DAY)) == ROUND_CAP


def test_the_block_renders_practise_today_without_ids_and_empty_when_none():
    full = render_tutor_block({}, "", (), practise_words(WORDS, _answered("pass"), DAY))
    empty = render_tutor_block({}, "", (), ())

    assert '        {word: "w1", meaning: "m1"}' in full and "id:" not in full.split("practise_today: [")[-1]
    assert "practise_today: [\n    ]" in empty and "must_say_today: [\n    ]" in empty
    assert "practise_today lists the words the learner must say whose result for today is already recorded" in full


def test_the_block_carries_how_to_talk_capped_at_400_characters():
    block = render_tutor_block({"how_to_talk": "x" * 500}, "", ())

    assert f'how_to_talk: "{"x" * 400}"' in block and "x" * 401 not in block
    assert "how_to_talk is how the learner wants to be talked to" in block
    assert 'how_to_talk: ""' in render_tutor_block({}, "", ())


# --- the lists of a lesson call: must_say capped, the latest lesson's phrases, open topics, one list per phrase -------

BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]


def _record(ledger, text, today=DAY, blocks_text=None, **args):
    out = write_learner_record(TEMPLATE, ledger, text, "", args, today=today, blocks_text=blocks_text)
    assert out.written, out.message
    return out.text


def _topics(*rows):
    """topics.md with one block per (topic, name[, plan]) row, B1 first."""
    text = ""
    for row in rows:
        topic, name, *plan = row
        text = _record(BLOCKS, text, op="add", topic=topic, name=name, **({"plan": plan[0]} if plan else {}))
    return text


def _say(text, word, day, topics=None, block=None):
    """`word` added on `day`, a say word with meaning `m <word>`, in `block` when given."""
    extra = {"block": block} if block else {}
    return _record(WORDS, text, today=day, blocks_text=topics, op="add", word=word, meaning=f"m {word}", use="say",
                   **extra)


def _pass(text, record_id, day, result="pass"):
    return _record(WORDS, text, today=day, op="update", id=record_id, result=result)


def test_must_say_today_holds_at_most_three_say_words_the_longest_due_first_and_leaves_recognise_words_out():
    text = _record(WORDS, "", today=DAY - timedelta(days=9), op="add", word="der Notfall", use="recognise")
    for back, word in ((5, "der Termin"), (1, "die Werkstatt"), (7, "das Training"), (3, "die Praxis")):
        text = _record(WORDS, text, today=DAY - timedelta(days=back), op="add", word=word, use="say")

    assert [w.word for w in must_say_words(WORDS, text, DAY)] == ["das Training", "der Termin", "die Praxis"]


def test_the_latest_lesson_fills_new_phrases_less_what_must_say_holds_and_the_rest_stays_due():
    topics = _topics(("Dentist", "Booking a check-up"))
    text = _say("", "der Termin", DAY - timedelta(days=10))
    text = _pass(text, "W1", DAY - timedelta(days=10))                               # due again since DAY - 9
    for word in ("der Zahnarzt", "die Zahnbürste", "die Praxis"):                    # the lesson of two days before
        text = _say(text, word, DAY - timedelta(days=2), topics, "B1")
    text = _pass(text, "W2", DAY - timedelta(days=1))                                 # due again today
    for record_id in ("W3", "W4"):                                                    # answered twice: not due today
        text = _pass(_pass(text, record_id, DAY - timedelta(days=2)), record_id, DAY - timedelta(days=1))

    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)

    assert [w.record_id for w in lists.must_say] == ["W1", "W2"]                      # the longest due first
    # W2 is the lesson's but must say, so not new; the call's cap leaves room for one: W3, not W4
    assert [(w.word, w.meaning) for w in lists.new] == [("die Zahnbürste", "m die Zahnbürste")]
    assert lists.practise == () and lists.topics == ("Dentist",)


def test_a_phrase_of_the_latest_lesson_already_answered_today_is_in_new_phrases_not_in_practise_today():
    topics = _topics(("Car service", "At the garage"))
    text = _say("", "das Training", DAY - timedelta(days=5))                          # no block: never a lesson's
    text = _pass(text, "W1", DAY - timedelta(days=5))
    text = _pass(text, "W1", DAY - timedelta(days=4))
    for word in ("die Werkstatt", "der Ölwechsel"):                                   # today's lesson, recalled today
        text = _say(text, word, DAY, topics, "B1")
    text = _pass(_pass(text, "W2", DAY), "W3", DAY, "fail")
    text = _pass(text, "W1", DAY)                                                     # answered today, not a lesson's

    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)

    assert lists.must_say == ()
    assert [w.record_id for w in lists.new] == ["W2", "W3"]
    assert [w.record_id for w in lists.practise] == ["W1"]                           # never twice
    every = [w.record_id for w in (*lists.must_say, *lists.new, *lists.practise)]
    assert len(every) == len(set(every))


def test_new_phrases_are_capped_at_three_and_empty_with_no_lesson():
    topics = _topics(("Gym", "Booking a class"))
    text = ""
    for index, word in enumerate(("das Training", "der Kurs", "die Umkleide", "das Handtuch")):
        extra = {"asked_for_more": "yes"} if index == 3 else {}
        text = _record(WORDS, text, blocks_text=topics, op="add", word=word, use="say", block="B1", **extra)
        text = _pass(text, f"W{index + 1}", DAY)

    assert [w.word for w in lesson_lists(WORDS, text, DAY, BLOCKS, topics).new] == ["das Training", "der Kurs",
                                                                                      "die Umkleide"]
    no_lesson = _say("", "der Termin", DAY)                                          # no block: no lesson
    assert lesson_lists(WORDS, no_lesson, DAY, BLOCKS, topics).new == ()
    assert new_phrases(WORDS, "") == ()


def test_topics_name_each_open_topic_once_leave_out_held_and_dropped_blocks_and_stop_at_eight():
    topics = _topics(("Dentist", "Booking a check-up"), ("Dentist", "At the reception"), ("Gym", "Booking a class"),
                     ("Car service", "At the garage", "dropped"))
    text = _say("", "das Training", DAY, topics, "B3")
    for day in (DAY, DAY + timedelta(days=1), DAY + timedelta(days=5)):              # step 3: the Gym block is held
        text = _pass(text, "W1", day)

    assert open_topics(BLOCKS, topics, WORDS, text) == ("Dentist",)
    many = _topics(*((f"Topic {n}", "Block") for n in range(1, 11)))
    assert open_topics(BLOCKS, many, WORDS, "") == tuple(f"Topic {n}" for n in range(1, 9))
    assert lesson_lists(WORDS, text, DAY).topics == ()                               # no topics.md ledger


def test_the_block_renders_every_list_and_each_empty_one_as_empty():
    full = render_tutor_block({}, "", (MustSayWord("W1", "der Termin", "the appointment"),),
                              (MustSayWord("W3", "das Training", "the workout"),),
                              (MustSayWord("W2", "die Praxis", "the practice"),), ("Dentist", "Gym"))
    empty = render_tutor_block({}, "", ())

    assert ('    new_phrases: [\n        {word: "die Praxis", meaning: "the practice"}\n    ]\n'
            '    practise_today: [\n        {word: "das Training", meaning: "the workout"}\n    ]\n'
            '    topics: [\n        "Dentist"\n        "Gym"\n    ]\n}') in full
    assert "W2" not in full and "W3" not in full                                    # practice lists carry no id
    for name in ("must_say_today", "new_phrases", "practise_today", "topics"):
        assert f"    {name}: [\n    ]" in empty


def test_the_framing_reads_the_new_lists_and_the_tool_under_every_value():
    for sentence in ("at most three, the longest due first",
                     "new_phrases lists the phrases of the learner's latest lesson in their project's chat",
                     "an empty new_phrases means the latest lesson's phrases are already in must_say_today or there was "
                     "no lesson",
                     "an empty topics means none is open",
                     "A phrase appears in one list only: must_say_today first, then new_phrases, then practise_today",
                     "learnt_phrases returns, on the learner's request, phrases they have learnt and answered at least "
                     "once, the weakest first"):
        assert sentence in TUTOR_BLOCK_FRAMING


# --- the call's three phrase lists together hold at most CALL_PHRASES_CAP phrases ----------------------------------

def _shop(*, due=(), lesson=(), answered=(), failed_lesson=False):
    """A words file: `due` say words due today (no block), then `lesson` phrases of today's lesson answered today (the
    first failed when `failed_lesson`), then `answered` say words answered today (no block). Ids follow that order."""
    topics = _topics(("Shopping", "Paying at the till"))
    text, number = "", 0
    for word in due:
        number += 1
        text = _pass(_say(text, word, DAY - timedelta(days=10)), f"W{number}", DAY - timedelta(days=10))
    for index, word in enumerate(lesson):                                             # due again since DAY - 9 above
        number += 1
        result = "fail" if failed_lesson and index == 0 else "pass"
        text = _pass(_say(text, word, DAY, topics, "B1"), f"W{number}", DAY, result)
    for word in answered:
        number += 1
        text = _pass(_say(text, word, DAY), f"W{number}", DAY)
    return text, topics


def _ids(words):
    return [w.record_id for w in words]


def test_the_three_lists_together_hold_at_most_three_phrases_when_all_three_are_full():
    from src.domain.coaching_types.learning.tutor_call_block import CALL_PHRASES_CAP

    text, topics = _shop(due=("¿Cuánto cuesta?",), lesson=("Con tarjeta, por favor", "La cuenta, por favor",
                                                         "¿Tiene bolsa?"), answered=("Nada más, gracias", "Hola"))
    assert len(must_say_words(WORDS, text, DAY)) == 1 and len(new_phrases(WORDS, text)) == 3
    assert len(practise_words(WORDS, text, DAY)) == 5                                  # its own behaviour, untrimmed

    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)

    assert CALL_PHRASES_CAP == 3
    assert len(lists.must_say) + len(lists.new) + len(lists.practise) == 3
    assert lists.topics == ("Shopping",)                                              # topics are names, not phrases


def test_the_cap_takes_must_say_first_then_new_phrases_then_practise_today():
    text, topics = _shop(due=("¿Cuánto cuesta?",), lesson=("Con tarjeta, por favor", "La cuenta, por favor",
                                                         "¿Tiene bolsa?"), answered=("Nada más, gracias",))
    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)
    assert (_ids(lists.must_say), _ids(lists.new), _ids(lists.practise)) == (["W1"], ["W2", "W3"], [])

    text, topics = _shop(lesson=("Con tarjeta, por favor",), answered=("Nada más, gracias", "Hola", "Adiós"))
    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)
    assert (_ids(lists.must_say), _ids(lists.new), _ids(lists.practise)) == ([], ["W1"], ["W2", "W3"])

    text, topics = _shop(due=("¿Cuánto cuesta?", "Con tarjeta, por favor", "La cuenta, por favor"),
                         lesson=("¿Tiene bolsa?",), answered=("Hola",))
    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)
    assert (_ids(lists.must_say), lists.new, lists.practise) == (["W1", "W2", "W3"], (), ())


def test_under_the_cap_a_phrase_is_still_in_one_list_only():
    # The lesson phrase failed today, so practise_words ranks it first; it stays in new_phrases only.
    text, topics = _shop(lesson=("Con tarjeta, por favor",), answered=("Nada más, gracias", "Hola"),
                         failed_lesson=True)
    assert _ids(practise_words(WORDS, text, DAY))[0] == "W1"

    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)

    assert (_ids(lists.new), _ids(lists.practise)) == (["W1"], ["W2", "W3"])
    every = _ids((*lists.must_say, *lists.new, *lists.practise))
    assert len(every) == len(set(every))


def test_fewer_than_three_phrases_available_are_all_kept():
    text, topics = _shop(due=("¿Cuánto cuesta?",), answered=("Con tarjeta, por favor",))
    lists = lesson_lists(WORDS, text, DAY, BLOCKS, topics)
    assert (_ids(lists.must_say), lists.new, _ids(lists.practise)) == (["W1"], (), ["W2"])


def test_the_framing_says_the_three_lists_together_hold_at_most_three_phrases():
    assert "the three lists together hold at most three phrases, filled in that order" in TUTOR_BLOCK_FRAMING


def test_a_courses_block_cuts_no_value_inside_a_word():
    long = " ".join(f"toyword{n}" for n in range(200))
    said = MustSayWord("W1", long, long)
    lists = LessonLists((said,), (said,), (said,), (long,))
    block = render_course_block({"language": long, "how_to_talk": long}, "", lists, long, Measure.UNIT)
    quoted = [json.loads(value) for value in re.findall(r'"(?:[^"\\]|\\.)*"', block.split(TUTOR_BLOCK_NAME, 1)[1])]
    cut = [value.split(" ")[-1] for value in quoted if "toyword" in value]
    assert len(cut) == 10 and set(cut) <= set(long.split())
