"""ListeningText (VOICE_CALL_LIVE_TEXT_RFC §4.12): which sentences of a spoken reply repeat a closed listening text.
How the pacer uses it, the leak cases included: `test_voice_live_text_pacer.py`."""
import pytest

from src.domain.voice_listening_text import AWAITED, CUT_SHORT, ListeningText

S1 = "El tren sale de la estación a las ocho de la mañana. "
S2 = "El viaje dura dos horas y pasa junto al mar. "
S3 = "El albergue está cerca."
TEXT = S1 + S2 + S3
QUESTION = " ¿A qué hora sale el tren?"
SHORT = "Me llamo Ana. Tengo un libro."   # a beginner's text: six words


def _kept(spoken: str, *, reading=None, finished: bool = True, cut: bool = False, text: str = TEXT):
    """Per sentence: kept back, shown, or None for undecided."""
    listening = ListeningText()
    listening.add(text)
    verdicts = listening.judge(spoken, reading=reading, finished=finished, cut=cut)
    assert not verdicts or verdicts[-1][0] == len(spoken)  # every character belongs to a sentence
    return [kept_back for _, kept_back in verdicts]


def test_the_reading_is_kept_back_up_to_its_last_sentence_and_the_question_after_it_is_shown():
    assert _kept("Escucha con atención. " + TEXT + QUESTION, reading=AWAITED) == [True, True, True, True, False]
    # The recogniser may leave the full stops out.
    assert _kept(TEXT.replace(".", "") + QUESTION, reading=AWAITED) == [True, False]
    # The rule for the reading ends with the text: a statement about it is shown.
    assert _kept(TEXT + " El albergue está lejos. ¿Verdadero o falso?", reading=AWAITED)[3:] == [False, False]


@pytest.mark.parametrize("spoken,text", [
    (S1 + "Luego viene otra cosa muy distinta. ¿Has entendido?", TEXT),   # the last sentence was changed
    (TEXT + QUESTION, "Un texto sobre un viaje en tren"),                 # a title in place of the text
    (TEXT + QUESTION, ""),                                                # nothing given
], ids=["changed-end", "title", "blank"])
def test_a_reading_whose_end_is_not_recognised_is_kept_back_whole(spoken, text):
    assert set(_kept(spoken, reading=AWAITED, text=text)) == {True}


def test_a_whole_reply_without_a_sentence_of_an_awaited_text_is_shown_once_it_is_complete():
    answer = "Claro, hablo más despacio. ¿Seguimos?"
    assert _kept(answer, reading=AWAITED, finished=False) == [None, None]
    assert _kept(answer, reading=AWAITED) == [False, False]
    assert _kept(answer, reading=AWAITED, finished=False, cut=True) == [True, True]   # what was coming is not known


@pytest.mark.parametrize("spoken,text,expected", [
    ("Otra vez: " + TEXT, TEXT, [False, True, True, True]),
    ("Otra vez. " + SHORT, SHORT, [False, True, True]),                         # two sentences, however short
    ("Otra vez. Tengo un libro.", "Tengo un libro negro.", [False, True]),        # most of a text
    ("Repito. Tengo un libro.", SHORT, [False, False]),                          # half of one
    ("de la estación a las ocho de la mañana. " + S2, TEXT, [True, True]),      # from the middle of a sentence
    (S1.lower().replace(".", "!") + S2, TEXT, [True, True]),                    # case and punctuation do not matter
    ("Muy bien, " + S1 + "¿Y el viaje?", TEXT, [False, False]),                 # a comment on an answer
    ("Verdadero o falso. Uno: " + S1 + "Dos: " + S2, TEXT, [False] * 5),        # one word is no sentence of the text
    ("¿El tren sale de la estación a las ocho de la mañana? ¿El viaje dura dos horas?", TEXT, [False, False]),
], ids=["again", "short-again", "most", "half", "resumed", "case", "comment", "true-or-false", "questions"])
def test_outside_the_reading_two_sentences_in_a_row_or_most_of_a_text_are_kept_back(spoken, text, expected):
    assert _kept(spoken, text=text) == expected


@pytest.mark.parametrize("changed,kept_back", [
    ("uno dos tres cuatro cinco seis siete ocho.", True),
    ("uno dos tres cuatro cinco seis ya no.", True),      # six words of eight in their places
    ("uno dos tres cuatro cinco si ya no.", False),       # five of eight
], ids=["same", "three-quarters", "less"])
def test_three_quarters_of_the_words_in_their_places_make_a_repeat(changed, kept_back):
    assert _kept(changed, text="Uno dos tres cuatro cinco seis siete ocho.") == [kept_back]


def test_after_a_reading_was_cut_a_repeat_of_any_length_is_kept_back_until_the_last_sentence():
    assert _kept("Sigo. " + S2 + "¿Bien? " + S3 + " " + S1 + "¿Verdad?", reading=CUT_SHORT) == [
        False, True, False, True, True, False]
    assert _kept("Sigo. " + S3 + " Muy bien. " + S1 + "¿Verdad?", reading=CUT_SHORT) == [
        False, True, False, False, False]


def test_a_question_that_stands_in_the_text_itself_is_part_of_it():
    dialogue = "¿A qué hora sale el tren de la costa? A las ocho de la mañana."
    assert _kept(dialogue, text=dialogue) == [True, True]


def test_what_is_still_being_said_is_undecided_and_so_is_a_single_repeat_before_it():
    assert _kept("Bien. El albergue está cerca. El vi", finished=False) == [False, None, None]
    assert _kept("Bien. El albergue está cerca. ", finished=False) == [False, None]
    assert _kept("Bien. El albergue está cerca. ") == [False, False]


def test_a_cut_decides_everything_and_keeps_back_a_repeat_of_any_length():
    assert _kept("Bien. El albergue está cerca. ", finished=False, cut=True) == [False, True]
    assert _kept("Bien. El tren sale", finished=False, cut=True) == [False, True]
    assert _kept("Bien. Ahora di", finished=False, cut=True) == [False, False]


def test_every_closed_text_counts_and_the_last_one_closed_is_the_one_being_read():
    listening = ListeningText()
    listening.add(TEXT)
    beach = "La playa es larga y tranquila en otoño. "
    assert [kept for _, kept in listening.judge(beach + "Hace frío.", reading=None, finished=True)] == [False, False]
    listening.add("La playa es larga y tranquila en otoño. Hace frío.")

    assert [kept for _, kept in listening.judge(S1 + S2, reading=None, finished=True)] == [True, True]
    assert [kept for _, kept in listening.judge(beach + "Hace frío.", reading=None, finished=True)] == [True, True]
    assert listening.end_in(TEXT) is None
    assert listening.end_in("La playa es larga. Hace frío. ¿Verdad?") == len("La playa es larga. Hace frío. ")


def test_only_the_statements_of_a_reading_without_given_words_are_learnt():
    listening = ListeningText()
    listening.add("un texto corto")
    assert listening.learn("¿Listos? ¿Empezamos?") is False
    assert listening.learn(SHORT + " ¿Cómo se llama la chica?") is True

    spoken = "Otra vez. " + SHORT + " ¿Cómo se llama la chica?"
    assert [kept for _, kept in listening.judge(spoken, reading=None, finished=True)] == [False, True, True, False]
    assert listening.learn(TEXT) is False   # the words are known now
