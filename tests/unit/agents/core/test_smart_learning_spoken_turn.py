"""A Learning project's owner turn that came as a voice note (`SPOKEN_TURN_KEY`): chat speech-to-text smooths grammar
and words, so the run gets the keyed note saying how the words arrived and `learner_record` refuses a word's result;
a typed turn, another project type and a turn that shows a voice tutor call's account are unchanged."""

from datetime import datetime, timezone

from src.domain.agent import AgentStatus
from src.domain.coaching_types.learning.learner_record_texts import (
    LEARNER_RECORD_TOOL,
    REASON_RESULT_SPOKEN,
    SPOKEN_TURN_NOTE,
)
from src.domain.project_inbox import (
    PROJECT_INBOX_KEY, InboxAddressee, InboxItem, InboxSource, InboxSourceKind, InboxWhose, items_to_context,
)
from src.domain.project_turn_keys import SPOKEN_TURN_KEY
from src.domain.system_fingerprint import wrap_system
from tests.support.scripted_llm import ScriptedLLM, tool_results, tools
from tests.support.tool_e2e import smart_message
from tests.unit.agents.core.test_smart_project_cache_prefix import ACCOUNT, CHANNEL, SETTING, SLUG, USER, _history
from tests.unit.agents.core.test_smart_project_catalogue import _World, smart_rig_for
from tests.unit.agents.core.turn_key_world import KEY

ANSWER = "obrigada, a casa, o livro"
ADD = {"kind": "word", "op": "add", "word": "a casa", "meaning": "the house"}
RESULT = {"kind": "word", "op": "update", "id": "W1", "result": "pass"}
NOTE = wrap_system(SPOKEN_TURN_NOTE, KEY)


def _message(*, spoken: bool, inbox=None):
    extra = {SPOKEN_TURN_KEY: True} if spoken else {}
    if inbox is not None:
        extra[PROJECT_INBOX_KEY] = items_to_context(inbox)
    return smart_message(ANSWER, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL, origin_platform="slack",
                         origin_channel_id="C0SHED", metadata={"channel_type": "channel"}, **_history(True), **extra)


def _tutor_summary() -> InboxItem:
    """A voice tutor call's account, as the tutor call service hands it to the project's inbox."""
    return InboxItem(item_id="i1", user_id=USER, account_id=ACCOUNT, addressee=InboxAddressee(ref=SLUG),
                     source=InboxSource(kind=InboxSourceKind.VOICE, turn_id="call:0a1b2c3d"),
                     whose=InboxWhose.SENDER_JUDGEMENT, text="Tutor call, 6 minutes: a casa used.",
                     created_at=datetime(2026, 12, 1, tzinfo=timezone.utc))


async def _run(project_type: str, message, *steps):
    world = _World()
    await world.sessions.create_project(USER, SLUG, project_type, SETTING)
    llm = ScriptedLLM([*steps, tools(("deliver_response", {"response": "Noted."}))])
    response = await smart_rig_for(world, llm).execute(message)
    assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
    return llm


def _last_user_texts(llm) -> list:
    last = [m for m in llm.requests[0].messages if m.role == "user"][-1]
    return [p.text for p in last.parts if p.text]


async def test_a_spoken_turn_in_a_learning_project_carries_the_note_and_refuses_a_words_result():
    llm = await _run("learning", _message(spoken=True), tools((LEARNER_RECORD_TOOL, ADD)),
                     tools((LEARNER_RECORD_TOOL, RESULT)))
    assert NOTE in _last_user_texts(llm)
    added, refused = [r for name, r in tool_results(llm) if name == LEARNER_RECORD_TOOL]
    assert "W1" in added and REASON_RESULT_SPOKEN not in added   # a word added from the request is still written
    assert refused.startswith("Tool note:") and REASON_RESULT_SPOKEN in refused


async def test_a_typed_turn_in_a_learning_project_records_the_result_and_has_no_note():
    llm = await _run("learning", _message(spoken=False), tools((LEARNER_RECORD_TOOL, ADD)),
                     tools((LEARNER_RECORD_TOOL, RESULT)))
    assert not any(SPOKEN_TURN_NOTE in t for t in _last_user_texts(llm))
    _, recorded = [r for name, r in tool_results(llm) if name == LEARNER_RECORD_TOOL]
    assert REASON_RESULT_SPOKEN not in recorded and "pass" in recorded


async def test_a_spoken_turn_that_shows_a_tutor_calls_account_records_the_calls_results():
    llm = await _run("learning", _message(spoken=True, inbox=[_tutor_summary()]), tools((LEARNER_RECORD_TOOL, ADD)),
                     tools((LEARNER_RECORD_TOOL, RESULT)))
    assert NOTE in _last_user_texts(llm)
    _, recorded = [r for name, r in tool_results(llm) if name == LEARNER_RECORD_TOOL]
    assert REASON_RESULT_SPOKEN not in recorded and "pass" in recorded


async def test_a_spoken_turn_in_another_project_type_gets_no_note():
    llm = await _run("goal", _message(spoken=True))
    assert not any(SPOKEN_TURN_NOTE in t for t in _last_user_texts(llm))


async def test_a_call_reviews_records_are_dated_by_the_calls_day_and_its_added_phrase_is_the_calls():
    from src.domain.llm import MessagePart
    from src.domain.coaching_types.learning.tutor_call_review_texts import RECORD_DAY_KEY, TUTOR_CALL_RUN_ORIGIN

    world = _World()
    await world.sessions.create_project(USER, SLUG, "learning", SETTING)
    message = smart_message("", interactive=False, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL,
                            current_message_parts=[MessagePart(text="[System: the learner sent a call]")],
                            origin_platform="slack", origin_channel_id="C0SHED", run_origin=TUTOR_CALL_RUN_ORIGIN,
                            **_history(True), **{RECORD_DAY_KEY: "2026-03-01"})
    llm = ScriptedLLM([tools((LEARNER_RECORD_TOOL, ADD)), tools((LEARNER_RECORD_TOOL, RESULT)),
                       tools(("deliver_response", {"response": "Noted."}))])

    response = await smart_rig_for(world, llm).execute(message)

    assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
    (line,) = [entry for entry in world.workspace.live_text(USER, f"projects/{SLUG}/words.md").splitlines() if entry]
    assert " · 2026-03-01 · " in line and "2026-03-01 pass" in line and line.endswith(" · call · - · 2026-03-01")
