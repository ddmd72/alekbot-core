"""A bound tutor call's summary (`domain/tutor_call_summary.py`): each required field is checked by code; a missing or
malformed one marks the item incomplete and nothing is dropped."""
from src.domain.project_inbox import TEXT_MAX_CHARS
from src.domain.tutor_call_summary import check_tutor_summary, render_summary_text

WHOLE = {
    "active_minutes": {"warm_up": 3, "words": 9.5},
    "words": [{"word": "das Haus", "state": "used"}, {"word": "der Baum", "state": "prompted"},
              {"word": "die Katze", "state": "failed"}],
    "step_2_verbatim": "Ich habe ein Haus.", "step_10_verbatim": "Morgen lerne ich mehr.",
    "task": "Say five sentences with das Haus.", "could_not_say": ["die Katze"],
}


def test_a_whole_summary_is_complete_and_renders_every_field():
    summary = check_tutor_summary(WHOLE)
    text = render_summary_text(summary, TEXT_MAX_CHARS)

    assert summary.incomplete == ()
    assert "active_minutes: warm_up 3, words 9.5" in text
    assert "used: das Haus" in text and "prompted: der Baum" in text and "failed: die Katze" in text
    assert "step_2_verbatim: Ich habe ein Haus." in text and "task: Say five sentences" in text
    assert "could_not_say: die Katze" in text and "incomplete" not in text


def test_each_missing_field_is_marked_incomplete_and_the_rest_is_kept():
    for field in WHOLE:
        summary = check_tutor_summary({k: v for k, v in WHOLE.items() if k != field})
        text = render_summary_text(summary, TEXT_MAX_CHARS)
        assert summary.incomplete == (field,)
        assert f"incomplete: {field}" in text
        assert text.count("incomplete") >= 2 or field == "words"


def test_a_malformed_word_entry_is_named_by_position_and_the_others_stay():
    given = {**WHOLE, "words": [{"word": "das Haus", "state": "used"}, {"word": "der Baum", "state": "maybe"}]}
    summary = check_tutor_summary(given)
    assert summary.incomplete == ("words[1]",) and summary.words == (("das Haus", "used"),)


def test_an_unreadable_output_is_every_field_incomplete():
    assert len(check_tutor_summary(["not", "an", "object"]).incomplete) == 6


def test_the_incomplete_mark_survives_the_length_cap():
    long = {**WHOLE, "step_2_verbatim": "x" * 5000, "words": None}
    text = render_summary_text(check_tutor_summary(long), 300)
    assert len(text) <= 300 and "incomplete: words" in text
