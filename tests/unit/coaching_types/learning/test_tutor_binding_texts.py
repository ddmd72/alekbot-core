"""What the tutor is told of the voice partner's binding: moving it takes no calls from another open course, since a call
names its course on the call screen (NATIVE_CALL_APP_RFC §5.8)."""
from src.domain.coaching_types.learning.learner_record_texts import tutor_binding_line, tutor_bound


def test_a_moved_binding_names_where_it_was_and_says_that_an_open_course_keeps_its_calls():
    said = tutor_bound("toy-english", "toy-spanish")
    assert "bound to this project (toy-english)" in said and "toy-spanish" in said
    assert "loses no calls" in said and "picks the course on the call screen" in said
    assert "no longer reach" not in said


def test_a_first_binding_and_a_repeated_one_speak_of_no_other_project():
    assert tutor_bound("toy-english", None) == (
        "Tool note: the voice tutor's calls are now bound to this project (toy-english).")
    assert tutor_bound("toy-english", "toy-english") == (
        "Tool note: the voice tutor's calls were already bound to this project (toy-english); nothing changed.")


def test_an_unbound_course_is_told_that_a_call_still_reaches_it():
    assert tutor_binding_line(True, "x") == "Lelik, the voice tutor: bound to this project; x"
    assert tutor_binding_line(False) == (
        "Lelik, the voice tutor: not bound to this project; a call still comes here when this is their only open course "
        "or they pick it on the call screen")
