"""The tutor call's block (`domain/tutor_call_block.py`): today's must-say words from the clock, the profile, the data
form. The files are written by the same tool that writes them in production."""
from datetime import date, timedelta

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.tutor_call_block import (
    TUTOR_BLOCK_FRAMING,
    TUTOR_LIVE_RULES,
    learner_profile,
    must_say_words,
    render_tutor_block,
)

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS, PROFILE = (TEMPLATE.ledgers_with_role(role)[0] for role in (RegistryRole.WORDS, RegistryRole.PROFILE))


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


def test_the_block_carries_the_profile_the_mode_and_the_words_as_quoted_values():
    profile = _write(PROFILE, "", op="add", language="German", minutes_per_day="20")
    words = _write(WORDS, "", op="add", word='das "Haus"', use="say")

    block = render_tutor_block(learner_profile(PROFILE, profile), "learning-practice", must_say_words(WORDS, words, DAY))

    assert 'language: "German"' in block and 'minutes_per_day: "20"' in block and 'mode: "learning-practice"' in block
    assert '{id: "W1", word: "das \\"Haus\\""}' in block


def test_a_project_with_no_profile_and_no_words_still_gives_an_empty_block():
    block = render_tutor_block(learner_profile(PROFILE, ""), "", must_say_words(WORDS, "", DAY))
    assert 'language: ""' in block and "must_say_today: [\n    ]" in block


def test_the_live_training_rules_close_the_block_after_the_data():
    words = _write(WORDS, "", op="add", word="das Haus", use="say")
    block = render_tutor_block({}, "", must_say_words(WORDS, words, DAY))

    assert block.endswith("\n}\n" + TUTOR_LIVE_RULES)
    assert "never put the word or phrase into your own question" in TUTOR_LIVE_RULES
    assert "ask for each must-say word again through a new situation" in TUTOR_LIVE_RULES


def test_the_live_rules_yield_to_the_persona_and_the_learners_wish():
    # Lelik's persona is the owner's baseline: where the lesson's rules meet it, the persona's rule wins, and the
    # learner's own language stays its last resort, so no rule here may send the call there first.
    assert "your persona's rule comes first" in TUTOR_LIVE_RULES
    assert "The learner's wish leads" in TUTOR_LIVE_RULES
    assert "translate" not in TUTOR_LIVE_RULES and "their own language only as your last resort" in TUTOR_LIVE_RULES
    # A recast gives an open word away like the word itself; the closing recheck comes before the wrap-up names it.
    assert "Recasting their attempt at that word into the right form gives it away" in TUTOR_LIVE_RULES
    assert "before you name what was practised" in TUTOR_LIVE_RULES and "wants to leave, skip this" in TUTOR_LIVE_RULES


def test_the_framing_tells_the_call_that_its_results_come_from_the_conversation_the_learner_sends():
    block = render_tutor_block({}, "", ())

    # No step after the call reports on its own any more: the learner sends the conversation, the project judges it.
    assert block.startswith(TUTOR_BLOCK_FRAMING)
    assert "may send the whole conversation to the project" in TUTOR_BLOCK_FRAMING
    assert "separate step" not in TUTOR_BLOCK_FRAMING and "summary" not in TUTOR_BLOCK_FRAMING
