"""`learnt_phrases` (`domain/voice_learnt_phrases.py`): the learnt list drawn at call start from the project's files
(every word not dropped with a result, the weakest first, capped), its config round trip, and the relay's answer:
at most twelve, filtered by topic and days, a phrase given once per call, a note for each empty case. The files are
written by the tool that writes them in production."""
import json
from datetime import date, timedelta

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.voice_learnt_phrases import (
    ALL_GIVEN,
    ANSWER_CAP,
    BAD_DAYS,
    LEARNT_CAP,
    LEARNT_PHRASES,
    MORE_LEFT,
    NO_MATCH,
    NONE_LEARNT,
    NONE_LEFT,
    LearntList,
    LearntPhrase,
    answer,
    learnt_from_words,
    learnt_phrases_tool_declaration,
)

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS, BLOCKS = (TEMPLATE.ledgers_with_role(role)[0] for role in (RegistryRole.WORDS, RegistryRole.BLOCKS))


def _write(ledger, text, today=DAY, blocks_text=None, **args):
    out = write_learner_record(TEMPLATE, ledger, text, "", args, today=today, blocks_text=blocks_text)
    assert out.written, out.message
    return out.text


TOPICS = _write(BLOCKS, _write(BLOCKS, "", op="add", topic="Dentist", name="Booking a check-up"),
                op="add", topic="Gym", name="Booking a class")


def _files():
    """W1 passed twice (step 2), W2 failed once then passed (step 1, a lapse), W3 last failed, W4 passed once (step 1,
    no lapse), W5 never answered, W6 answered then dropped."""
    text = ""
    plan = [("der Termin", "B1", ["pass", "pass"]), ("die Praxis", "B1", ["fail", "pass"]),
            ("das Training", "B2", ["pass", "fail"]), ("der Kurs", "B2", ["pass"]), ("die Umkleide", "B2", []),
            ("das Handtuch", "", ["pass"])]
    for index, (word, block, results) in enumerate(plan, start=1):
        extra = {"block": block} if block else {}
        text = _write(WORDS, text, today=DAY - timedelta(days=10 - index), blocks_text=TOPICS, op="add", word=word,
                      meaning=f"m {word}", use="say", asked_for_more="yes", **extra)
        for offset, result in enumerate(results):
            text = _write(WORDS, text, today=DAY - timedelta(days=3 - offset), op="update", id=f"W{index}",
                          result=result)
    return _write(WORDS, text, op="drop", id="W6", measure="not needed")


def test_the_learnt_list_is_every_answered_word_not_dropped_the_weakest_first():
    phrases = learnt_from_words(WORDS, _files(), BLOCKS, TOPICS)

    # A last fail first; then the lower step; then more lapses (W2 and W4 are both on step 1).
    assert [p.word for p in phrases] == ["das Training", "die Praxis", "der Kurs", "der Termin"]
    weakest = phrases[0]
    assert (weakest.meaning, weakest.topic, weakest.last_fail, weakest.lapses) == ("m das Training", "Gym", True, 1)
    assert weakest.added == DAY - timedelta(days=7) and weakest.last_result_day == DAY - timedelta(days=2)
    assert learnt_from_words(WORDS, _files(), None, "")[0].topic == ""             # no topics.md: no topic


def test_the_learnt_list_is_capped():
    # One answered word as the tool writes it, repeated under new ids and words (a write per word would take seconds).
    line = _write(WORDS, _write(WORDS, "", op="add", word="w1"), op="update", id="W1", result="pass").strip()
    text = "\n".join(line.replace("W1 · w1 ·", f"W{n} · w{n} ·", 1) for n in range(1, LEARNT_CAP + 3)) + "\n"
    phrases = learnt_from_words(WORDS, text, None, "")
    assert len(phrases) == LEARNT_CAP and phrases[-1].word == f"w{LEARNT_CAP}"


def test_the_config_reads_back_and_any_other_shape_is_no_list():
    learnt = LearntList(DAY, learnt_from_words(WORDS, _files(), BLOCKS, TOPICS))
    assert LearntList.from_config(json.loads(json.dumps(learnt.to_config()))) == learnt
    good = learnt.to_config()
    for bad in (None, [], {"day": "2026-03-02"}, {**good, "day": "soon"},
                {**good, "phrases": [{**good["phrases"][0], "step": "2"}]},
                {**good, "phrases": [{**good["phrases"][0], "last_fail": 1}]},
                {**good, "phrases": [{k: v for k, v in good["phrases"][0].items() if k != "topic"}]}):
        assert LearntList.from_config(bad) is None


def _phrase(word, topic="Gym", added=DAY, step=1, lapses=0, last_fail=False):
    return LearntPhrase(word, f"m {word}", topic, added, added, step, lapses, last_fail)


def _shown(text):
    return [json.loads(line.split("word: ", 1)[1].split(", meaning:", 1)[0])
            for line in text.splitlines() if line.startswith("    {word: ")]


def test_the_answer_is_at_most_twelve_the_weakest_first_and_asking_again_brings_the_next():
    learnt = LearntList(DAY, tuple(_phrase(f"w{n}", step=n % 4) for n in range(1, ANSWER_CAP + 6)))
    given: set = set()

    first, now = answer(learnt, "{}", given)
    given.update(now)
    second, later = answer(learnt, "", given)
    given.update(later)
    third, _ = answer(learnt, None, given)

    assert first.startswith(f"{LEARNT_PHRASES}: [") and first.endswith(MORE_LEFT)
    assert len(_shown(first)) == ANSWER_CAP and _shown(first)[:4] == ["w4", "w8", "w12", "w16"]  # step 0 first
    assert len(_shown(second)) == 5 and second.endswith(NONE_LEFT)
    assert set(_shown(first)).isdisjoint(_shown(second))
    assert third == ALL_GIVEN


def test_topic_and_days_filter_case_and_spaces_aside():
    learnt = LearntList(DAY, (_phrase("das Training", "Gym", DAY - timedelta(days=20)),
                              _phrase("der Termin", "Dentist", DAY - timedelta(days=2)),
                              _phrase("der Kurs", "Gym", DAY - timedelta(days=1))))

    assert _shown(answer(learnt, json.dumps({"topic": "  gym "}), set())[0]) == ["das Training", "der Kurs"]
    assert _shown(answer(learnt, json.dumps({"days": 2}), set())[0]) == ["der Termin", "der Kurs"]
    assert _shown(answer(learnt, {"topic": "Gym", "days": "7"}, set())[0]) == ["der Kurs"]
    assert _shown(answer(learnt, json.dumps({"days": 0.0}), set())[0]) == []        # nothing added today
    assert answer(learnt, json.dumps({"days": 0}), set())[0] == NO_MATCH


@pytest.mark.parametrize("arguments, expected", [
    (json.dumps({"topic": "Car service"}), NO_MATCH),
    (json.dumps({"days": -1}), BAD_DAYS),
    (json.dumps({"days": "a week"}), BAD_DAYS),
    (json.dumps({"days": True}), BAD_DAYS),
], ids=["unknown-topic", "negative-days", "words-for-days", "bool-days"])
def test_each_empty_or_bad_ask_gets_its_own_note_and_gives_nothing(arguments, expected):
    learnt = LearntList(DAY, (_phrase("das Training"),))
    assert answer(learnt, arguments, set()) == (expected, ())


def test_a_learner_with_nothing_learnt_gets_the_nothing_learnt_note_whatever_was_asked():
    for arguments in ("{}", json.dumps({"topic": "Gym", "days": 3})):
        assert answer(LearntList(DAY, ()), arguments, set()) == (NONE_LEARNT, ())


def test_a_value_cannot_close_the_answer_or_pose_as_a_line():
    learnt = LearntList(DAY, (_phrase('der "Kurs"\n    ]'),))
    text, _ = answer(learnt, "{}", set())
    assert text.count("\n") == 3 and '\\"Kurs\\"' in text


def test_the_tool_takes_an_optional_topic_and_days_and_says_it_records_nothing():
    tool = learnt_phrases_tool_declaration()
    assert tool["name"] == LEARNT_PHRASES and set(tool["parameters"]["properties"]) == {"topic", "days"}
    assert tool["parameters"]["properties"]["days"]["type"] == "integer"
    assert "required" not in tool["parameters"]
    assert "judges this call only on must_say_today, so these phrases get no result from it" in tool["description"]
