"""`parse_call_text_request` and `summarizer_turns`: both entry shapes, every refusal, the entry cap."""
import pytest

from src.domain.call_text_file import (
    MAX_CALL_DURATION_S,
    MAX_CALL_TEXT_ENTRIES,
    CallTextEntry,
    CallTextTooLarge,
    entries_from_turns,
    parse_call_text_request,
    summarizer_turns,
)
from src.domain.voice_mode import VoiceMode

PAIR = {"source": "We have a booking under RM-55120.", "translation": "Abbiamo una prenotazione con il codice RM-55120."}
BLOCK = {"question": "How do I say it?", "answer": "Quisiera un café con leche"}


def body(**changes):
    base = {"target": "drive", "mode": "interpreter", "duration_s": 61.5, "entries": [PAIR]}
    base.update(changes)
    return base


def test_a_translation_pair_parses():
    req = parse_call_text_request(body(entries=[{**PAIR, "interrupted": True}]))
    assert req.target == "drive" and req.mode is VoiceMode.INTERPRETER and req.duration_s == 61.5
    assert req.entries == (CallTextEntry(PAIR["source"], PAIR["translation"], interrupted=True),)


def test_a_lelik_block_parses_and_is_marked():
    req = parse_call_text_request(body(target="chat", mode="tutor", entries=[BLOCK]))
    assert req.entries == (CallTextEntry(BLOCK["question"], BLOCK["answer"], lelik=True),)


def test_an_empty_side_is_allowed():
    req = parse_call_text_request(body(entries=[{"source": "", "translation": "ok"}]))
    assert req.entries[0].source == ""


@pytest.mark.parametrize("bad", [
    None, [], "text",
    body(target="email"), body(target=None),
    body(mode="lelik"), body(mode="nope"), body(mode=None),
    body(duration_s="5"), body(duration_s=True), body(duration_s=-1), body(duration_s=MAX_CALL_DURATION_S + 1),
    body(duration_s=None),
    body(entries=[]), body(entries="x"), body(entries={}),
    body(entries=["x"]),
    body(entries=[{"source": "a"}]),
    body(entries=[{**PAIR, "extra": 1}]),
    body(entries=[{**PAIR, **BLOCK}]),
    body(entries=[{"source": 1, "translation": "b"}]),
    body(entries=[{"source": "a", "translation": None}]),
    body(entries=[{**PAIR, "interrupted": "yes"}]),
    body(entries=[{**PAIR, "interrupted": 1}]),
    body(entries=[{"question": "q"}]),
    body(entries=[{"question": 1, "answer": "a"}]),
])
def test_a_malformed_body_is_refused(bad):
    with pytest.raises(ValueError) as caught:
        parse_call_text_request(bad)
    assert not isinstance(caught.value, CallTextTooLarge)


NOTE = {"note": "The learner said it without help."}


def test_a_tutor_call_to_its_project_takes_notes_in_conversation_order():
    req = parse_call_text_request(body(target="project", mode="tutor", entries=[PAIR, NOTE, BLOCK]))
    assert req.target == "project" and req.mode is VoiceMode.TUTOR
    assert req.entries == (CallTextEntry(PAIR["source"], PAIR["translation"]),
                           CallTextEntry("", NOTE["note"], note=True),
                           CallTextEntry(BLOCK["question"], BLOCK["answer"], lelik=True))


@pytest.mark.parametrize("bad", [
    body(target="project"),                                       # an interpreter call has no project
    body(target="drive", mode="tutor", entries=[PAIR, NOTE]),     # notes go to the project only
    body(target="chat", mode="tutor", entries=[NOTE]),
    body(target="project", mode="tutor", entries=[{"note": 1}]),
    body(target="project", mode="tutor", entries=[{**NOTE, "extra": 1}]),
    body(target="project", mode="tutor", entries=[{**NOTE, **PAIR}]),
], ids=["interpreter-to-project", "note-to-drive", "note-to-chat", "note-not-text", "note-extra-key", "note-and-pair"])
def test_a_project_body_outside_its_shape_is_refused(bad):
    with pytest.raises(ValueError):
        parse_call_text_request(bad)


def test_the_duration_bounds_are_inclusive():
    assert parse_call_text_request(body(duration_s=0)).duration_s == 0.0
    assert parse_call_text_request(body(duration_s=MAX_CALL_DURATION_S)).duration_s == MAX_CALL_DURATION_S


def test_the_entry_cap_is_inclusive():
    assert len(parse_call_text_request(body(entries=[PAIR] * MAX_CALL_TEXT_ENTRIES)).entries) == MAX_CALL_TEXT_ENTRIES


def test_one_entry_over_the_cap_is_too_large():
    with pytest.raises(CallTextTooLarge):
        parse_call_text_request(body(entries=[PAIR] * (MAX_CALL_TEXT_ENTRIES + 1)))


def test_the_summarizer_reads_what_was_said_and_the_reply():
    entries = (CallTextEntry("a", "b"), CallTextEntry("q", "r", lelik=True))
    assert summarizer_turns(entries) == [{"kind": "exchange", "request_text": "a", "response_text": "b",
                                          "interrupted": False},
                                         {"kind": "ask", "request_text": "q", "response_text": "r"}]


# ------------------------------------------------------------------ the project target: the server's own record


@pytest.mark.parametrize("entries", [None, [PAIR, BLOCK], [{"note": "kept by the page"}], "not even a list"],
                         ids=["no-entries", "page-lines", "page-note", "malformed"])
def test_a_tutor_call_to_its_project_parses_with_or_without_entries_and_reads_none(entries):
    raw = body(target="project", mode="tutor")
    if entries is None:
        del raw["entries"]
    else:
        raw["entries"] = entries

    req = parse_call_text_request(raw)

    assert req.target == "project" and req.mode is VoiceMode.TUTOR and req.duration_s == 61.5
    assert req.entries == () and req.opening is None and req.started is None


def test_a_body_never_sets_when_the_call_started():
    req = parse_call_text_request(body(target="project", mode="tutor", started="2026-03-29T01:30:00+00:00"))
    assert req.started is None


def _turn(request_text, response_text, finish_reason="completed"):
    return {"request_text": request_text, "response_text": response_text, "started_at": "2026-03-29T01:30:00+00:00",
            "ended_at": "2026-03-29T01:30:04+00:00", "finish_reason": finish_reason}


def test_each_reported_turn_is_one_exchange_in_call_order():
    turns = [_turn("", "Hola, ¿qué tal?"), _turn("Quisiera un café.", "Muy bien, otra vez", "interrupted"),
             _turn("Un café con leche.", "Perfecto.")]

    assert entries_from_turns(turns) == (CallTextEntry("", "Hola, ¿qué tal?"),
                                         CallTextEntry("Quisiera un café.", "Muy bien, otra vez", interrupted=True),
                                         CallTextEntry("Un café con leche.", "Perfecto."))


def test_a_turn_with_neither_text_is_left_out_and_bare_texts_are_enough():
    turns = [_turn("", ""), {"request_text": "Gracias.", "response_text": "De nada."}]
    assert entries_from_turns(turns) == (CallTextEntry("Gracias.", "De nada."),)


def test_no_turns_give_no_entries():
    assert entries_from_turns([]) == ()


@pytest.mark.parametrize("bad", [
    None, "turns", {"request_text": "a", "response_text": "b"},
    [None], ["a turn"],
    [{"request_text": "a"}],
    [{"response_text": "b"}],
    [{**_turn("a", "b"), "extra": 1}],
    [_turn(1, "b")],
    [_turn("a", None)],
    [_turn("a", "b", finish_reason=True)],
], ids=["none", "string", "one-object", "none-turn", "string-turn", "no-response", "no-request", "extra-key",
        "request-not-text", "response-not-text", "finish-not-text"])
def test_a_malformed_turn_list_is_refused(bad):
    with pytest.raises(ValueError) as caught:
        entries_from_turns(bad)
    assert not isinstance(caught.value, CallTextTooLarge)


def test_turns_over_the_cap_are_too_large():
    assert len(entries_from_turns([_turn("a", "b")] * MAX_CALL_TEXT_ENTRIES)) == MAX_CALL_TEXT_ENTRIES
    with pytest.raises(CallTextTooLarge):
        entries_from_turns([_turn("a", "b")] * (MAX_CALL_TEXT_ENTRIES + 1))
