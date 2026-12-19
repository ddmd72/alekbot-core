"""The Learning state block in Smart's run (`domain/learning_state.py`, alek-ops `designs/learning_state_layer.md` §2.2):
a Learning run under the playbook pilot ends the learner's message with one keyed, turn-local part rendered from the
pilot's run-start read, directly before the placed cards, even when no card is placed; it carries the bot's latest note
inside it; the ranker's trace holds the same lines; it is never stored. A project without a state read (no pilot, or
no words ledger) shows no block, and the note then rides the ordinary hint part. Same world as the turn-note tests."""
import json
from datetime import date, datetime, timedelta, timezone

from src.adapters.filesystem_playbook_loader import load_playbook
from src.domain.learning_run_start import LearningRunStart
from src.domain.learning_session import new_session
from src.domain.learning_state import render_learning_state
from src.domain.learning_state_inputs import LearningStateInputs
from src.domain.playbook import PlaybookTrace
from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, project_session_id
from src.domain.system_fingerprint import wrap_system
from src.domain.turn_note import ReplyNote
from src.domain.turn_note_render import render_turn_note
from src.infrastructure.playbook_pilot import PlaybookPilot
from src.infrastructure.turn_fingerprint import keyed_header
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.support.tool_e2e import smart_message, smart_rig
from tests.unit.agents.core.test_smart_playbook_pilot import STUB
from tests.unit.agents.core.test_smart_project_cache_prefix import (  # noqa: F401  (the `world` fixture)
    ACCOUNT, CHANNEL, KEY, OWN, SETTING, STORE_CLOCK, USER, ZONE, ProjectPromptBuilder, world,
)

ROOM = "tutor-room"
NOTE = ReplyNote(reply_purpose="step 2 of 3, noticing", expected_answer="the second; a wrong pick shows a gap",
                 next_step="two more items")
ANSWER = json.dumps({"full_response": "Next item.", "response_summary": "Item 📋", **NOTE.model_dump()})
HEADER = "Learning state at this turn"


class _Reader:
    """A start reader that answers one fixed state (the day and the mark of the clock below)."""

    def __init__(self, state=None) -> None:
        self.state, self.calls = state, []

    async def __call__(self, user_id, slug, day, now):
        self.calls.append((user_id, slug, day))
        state = self.state or LearningStateInputs(
            now=now, today=day, session=new_session("first meeting with a grammar form", "a group meeting needs "
                                                    "questions", ["task", "explain"], None, now - timedelta(days=1)))
        return LearningRunStart(session_read=True, at=now, state=state)


async def _run(world, reader, *, pilot=True, own=OWN[1], note=NOTE, project_type="learning"):
    await world.sessions.create_project(USER, ROOM, project_type, SETTING, state_snapshot="Lesson: open")
    if note is not None:
        await world.sessions.append_owner_turn(
            USER, ROOM, turn_id="t1", started_at=STORE_CLOCK, text=OWN[0], tool_activity="", answer="ok",
            prompt_tokens=None, note=note, run_started_at=STORE_CLOCK)
    traces = []
    held = PlaybookPilot(load_playbook(STUB), start_reader=reader, trace_sink=traces.append,
                         clock=lambda: STORE_CLOCK + timedelta(hours=1)) if pilot else None
    llm = ScriptedLLM([tools(("deliver_response", {"response": ANSWER}))])
    agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]), session_store=world.reader,
                      user_timezone=ZONE, project_prompts=world.prompts, playbook_pilot=held)
    message = smart_message(own, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL, interactive_delivery=True, **{
        HISTORY_SESSION_ID_KEY: project_session_id(USER, ROOM), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL})
    response = await agent.execute(message)
    return response, llm, traces


def _parts(llm):
    return llm.requests[0].messages[-1].parts


def _state_part(llm):
    found = [p for p in _parts(llm) if p.text and HEADER in p.text]
    return found[0] if found else None


async def test_every_learning_run_under_the_pilot_ends_with_one_keyed_turn_local_state_part(world):
    reader = _Reader()
    response, llm, _ = await _run(world, reader)
    part = _state_part(llm)
    state = (await reader(USER, ROOM, date(2026, 11, 2), STORE_CLOCK + timedelta(hours=1))).state
    header, lines = render_learning_state(state.__class__(**{**state.__dict__, "note": None}), ZONE)
    assert part is not None and part.turn_local is True
    assert part.text.startswith(wrap_system(header, KEY) + "\n")
    assert "Session: " in part.text and "Words: " in part.text
    assert [p for p in _parts(llm) if p.text and HEADER in p.text] == [part]       # exactly one
    assert response.status.value == "success"


async def test_the_state_part_comes_before_the_last_part_and_after_every_other_turn_local_part(world):
    _, llm, _ = await _run(world, _Reader())
    texts = [p.text for p in _parts(llm)]
    at = next(i for i, t in enumerate(texts) if t and HEADER in t)
    assert at > 0 and not [t for t in texts[at + 1:] if t and HEADER in t]
    assert all(p.turn_local for p in _parts(llm)[at:])


async def test_the_latest_note_rides_inside_the_state_part_and_no_separate_hint_part_is_added(world):
    _, llm, _ = await _run(world, _Reader())
    part = _state_part(llm)
    stored = (await world.store.get_project(USER, ROOM)).turn_note
    _, note_lines = render_turn_note(stored, ZONE)
    assert all(line in part.text for line in note_lines)
    assert not [p for p in _parts(llm) if p.text and HEADER not in p.text and "Your note on your reply of" in p.text]


async def test_the_state_lines_ride_the_trace_to_the_ranker_and_nothing_is_stored(world):
    _, llm, traces = await _run(world, _Reader())
    part = _state_part(llm)
    assert traces[0].learning_state and all(line in part.text for line in traces[0].learning_state)
    assert part.turn_local is True                      # a turn-local part is never stored (`end_last_user_message`)


async def test_no_state_part_without_the_pilot_and_the_note_rides_the_ordinary_hint(world):
    _, llm, _ = await _run(world, _Reader(), pilot=False)
    assert _state_part(llm) is None
    assert [p for p in _parts(llm) if p.text and "Your note on your reply of" in p.text]


async def test_no_state_part_when_the_read_found_no_state_and_the_note_keeps_its_hint(world):
    class _NoState(_Reader):
        async def __call__(self, user_id, slug, day, now):
            return LearningRunStart(session_read=True, at=now)

    _, llm, _ = await _run(world, _NoState())
    assert _state_part(llm) is None
    assert [p for p in _parts(llm) if p.text and "Your note on your reply of" in p.text]


async def test_a_project_of_another_type_gets_no_state_part_and_no_read(world):
    reader = _Reader()
    _, llm, _ = await _run(world, reader, project_type="demo-template")
    assert _state_part(llm) is None and reader.calls == []
