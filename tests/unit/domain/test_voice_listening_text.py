"""ListeningText (VOICE_CALL_LIVE_TEXT_RFC §4.12): which sentences of a spoken reply repeat a closed listening text.
How the pacer uses it, the leak cases included: `test_voice_live_text_pacer.py`."""
import pytest

from src.domain.voice_listening_text import ListeningText

S1 = "El tren sale de la estación a las ocho de la mañana. "
S2 = "El viaje dura dos horas y pasa junto al mar. "
S3 = "El albergue está cerca."
TEXT = S1 + S2 + S3
QUESTION = " ¿A qué hora sale el tren?"


def _judge(spoken: str, *, reading: bool = False, finished: bool = True, cut: bool = False, text: str = TEXT):
    """(sentence, kept back) pairs; None = undecided."""
    listening = ListeningText()
    listening.add(text)
    verdicts, start, out = listening.judge(spoken, reading=reading, finished=finished, cut=cut), 0, []
    for verdict in verdicts:
        out.append((spoken[start:verdict.end].strip(), verdict.closed))
        start = verdict.end
    assert start == len(spoken)  # every character belongs to a sentence
    return out


def _kept(spoken: str, **kwargs):
    return [closed for _, closed in _judge(spoken, **kwargs)]


def test_the_reading_is_kept_back_up_to_its_last_sentence_and_the_question_after_it_is_shown():
    assert _judge("Escucha con atención. " + TEXT + QUESTION, reading=True) == [
        ("Escucha con atención.", True), (S1.strip(), True), (S2.strip(), True), (S3, True), (QUESTION.strip(), False)]


@pytest.mark.parametrize("spoken,text", [
    (S1 + "Luego viene otra cosa muy distinta. ¿Has entendido?", TEXT),   # the last sentence was changed
    (TEXT + QUESTION, "Un texto sobre un viaje en tren"),                 # a title in place of the text
    (TEXT + QUESTION, ""),                                                # nothing given
], ids=["changed-end", "title", "blank"])
def test_a_reading_whose_end_is_not_recognised_is_kept_back_whole(spoken, text):
    assert set(_kept(spoken, reading=True, text=text)) == {True}


@pytest.mark.parametrize("spoken,expected", [
    ("Otra vez: " + TEXT, [False, True, True, True]),                       # a second reading with an introduction
    ("de la estación a las ocho de la mañana. " + S2, [True, True]),        # resumed in the middle of a sentence
    (S1.replace("ocho", "8"), [True]),                                      # one word written another way
    (S1.lower().replace(".", "!"), [True]),                                 # case and punctuation do not matter
    ("Muy bien, el tren sale a las ocho. ¿Y el viaje?", [False, False]),    # a comment on an answer
    ("Exacto: el albergue está cerca. Seguimos.", [False, False, False]),   # a quotation of under eight words
    ("¿El tren sale de la estación a las ocho de la mañana?", [False]),     # a question made of the text's words
    (QUESTION.strip(), [False]),
], ids=["second", "resumed", "digit", "case", "comment", "quotation", "true-or-false", "question"])
def test_outside_the_reading_only_a_repeat_of_the_text_is_kept_back(spoken, expected):
    assert _kept(spoken) == expected


def test_a_question_that_stands_in_the_text_itself_is_part_of_it():
    dialogue = "¿A qué hora sale el tren de la costa? A las ocho de la mañana."
    assert _kept(dialogue, text=dialogue) == [True, True]


def test_what_is_still_being_said_is_undecided_and_so_is_a_short_repeat_before_it():
    assert _kept("Bien. El albergue está cerca. El vi", finished=False) == [False, None, None]
    assert _kept("Bien. El albergue está cerca. ", finished=False) == [False, None]
    assert _kept("Bien. El albergue está cerca. ") == [False, False]
    assert _kept(S1 + "El vi", finished=False) == [True, None]


def test_a_cut_decides_everything_and_keeps_back_a_repeat_of_any_length():
    assert _kept("Bien. El tren sale", finished=False, cut=True) == [False, True]
    assert _kept("Bien. Ahora di", finished=False, cut=True) == [False, False]


def test_every_closed_text_counts_and_the_last_one_closed_is_the_one_being_read():
    listening = ListeningText()
    listening.add(TEXT)
    listening.add("La playa es larga y tranquila en otoño. Hace frío.")

    assert [v.closed for v in listening.judge(S2, reading=False, finished=True)] == [True]
    assert not listening.read_to_end(TEXT)
    assert listening.read_to_end("La playa es larga. Hace frío.")
