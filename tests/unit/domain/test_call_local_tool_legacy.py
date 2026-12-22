"""The relay's reading of a call config without the call-local tools (`domain/call_local_tool_legacy.py`,
COACHING_PLATFORM_RFC §6.6): a frozen copy of what the older main service wrote and the older relay answered. Pinned
here to Learning's originals (`voice_learnt_phrases`, `voice_lesson_note`), so the copy cannot drift from them."""
import json
from datetime import date

from src.domain.call_local_tool import Collect, ServeList, collect, serve
from src.domain.call_local_tool_legacy import LEGACY_LEARNT_FIELD, legacy_tools
from src.domain.coaching_types.learning.voice_learnt_phrases import (
    LEARNT_FIELD, LEARNT_PHRASES, LearntList, LearntPhrase, answer, learnt_phrases_tool,
    learnt_phrases_tool_declaration,
)
from src.domain.coaching_types.learning.voice_lesson_note import LESSON_NOTE, LESSON_NOTE_OK, NOTE, parse_lesson_note

DAY = date(2026, 3, 2)
LEARNT = LearntList(DAY, (
    LearntPhrase("die Hantel", "the dumbbell", "Gym", date(2026, 2, 27), DAY, 2, 0, False),
    LearntPhrase("der Spind " + "x" * 120, "the locker", "Gym", date(2026, 3, 1), DAY, 1, 1, True),
    LearntPhrase("das Handtuch", "the towel", "", date(2026, 1, 3), DAY, 1, 2, False),
))


def _legacy(config):
    tools, problems = legacy_tools(config)
    assert problems == ()
    return tools


def test_the_old_list_reads_as_the_same_served_list_learning_writes_beside_it():
    config = {"tools": [learnt_phrases_tool_declaration()], LEARNT_FIELD: LEARNT.to_config()}
    _, learnt = _legacy(config)
    assert isinstance(learnt, ServeList)
    assert learnt == learnt_phrases_tool(LearntList.from_config(LEARNT.to_config()))
    assert learnt == learnt_phrases_tool(LEARNT)                 # the texts are cut alike, whichever list it is built from


def test_the_old_list_is_answered_as_the_older_relay_answered_it_for_every_ask():
    _, learnt = _legacy({LEARNT_FIELD: LEARNT.to_config()})
    old = LearntList.from_config(LEARNT.to_config())
    for arguments in ("{}", json.dumps({"topic": " gym"}), json.dumps({"topic": "Car"}), json.dumps({"days": 2}),
                      json.dumps({"days": -1}), json.dumps({"days": 0, "topic": "Gym"}), None):
        assert serve(learnt, arguments, set()) == answer(old, arguments, set())
    assert serve(learnt, "{}", {"die hantel"}) == answer(old, "{}", {"die hantel"})
    empty = LearntList(DAY, ())
    assert serve(_legacy({LEARNT_FIELD: empty.to_config()})[1], "{}", set()) == answer(empty, "{}", set())


def test_the_declaration_is_the_sessions_own_and_the_bare_name_without_one():
    assert _legacy({LEARNT_FIELD: LEARNT.to_config()})[1].declaration == {"name": LEARNT_PHRASES}
    with_tools = {"tools": [learnt_phrases_tool_declaration()], LEARNT_FIELD: LEARNT.to_config()}
    assert _legacy(with_tools)[1].declaration == learnt_phrases_tool_declaration()


def test_lesson_note_is_always_a_collect_tool_that_parses_as_the_original():
    (note,) = _legacy({"tools": []})
    assert isinstance(note, Collect) and note.name == LESSON_NOTE and note.fields == (NOTE,)
    assert note.ack == LESSON_NOTE_OK
    for arguments in (json.dumps({NOTE: "  slow on the past tense "}), json.dumps({NOTE: ""}), "{", None,
                      json.dumps({"other": "x"}), json.dumps({NOTE: 3})):
        assert collect(note, arguments) == parse_lesson_note(arguments)


def test_an_unreadable_old_list_is_a_problem_and_no_list_never_repaired():
    for bad in ({"day": "soon", "phrases": []}, {"phrases": "none"}, [], {"day": "2026-03-02", "phrases": [{}]}):
        tools, problems = legacy_tools({LEGACY_LEARNT_FIELD: bad})
        assert [t.name for t in tools] == [LESSON_NOTE] and len(problems) == 1
    assert LEGACY_LEARNT_FIELD == LEARNT_FIELD
