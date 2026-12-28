"""The calls of a course over the graph `main()` builds with Learning registered (COACHING_PLATFORM_RFC §5.6.2): the sheet of
a lesson in the voice partner's block, the call that was kept unsent told of as a repeat, and a sent call nobody could
read, tried again by itself at the learner's waking hours or at once when they send it again.

The parts have tests of their own; here the queue, the course's store and the owner inbox are composition's. Every value is
a marker."""
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock

import pytest

from src.composition.tutor_call_setup import build_tutor_call_handoff
from src.domain.coaching_types.learning.call_tries import LAST_TRY, LATE_HOURS, MAX_REVIEW_TRIES
from src.domain.coaching_types.learning.tutor_call_block import COURSE_BLOCK_FRAMING, TUTOR_BLOCK_NAME
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.local_time import local_moment
from src.domain.voice_mode import VoiceMode
from src.services.voice_call_setup_service import VoiceCallSetupService
from tests.support.cloud_tasks_fake import FakeCloudTasksClient
from tests.support.prod_graph import ACCOUNT_ID, USER_ID
from tests.support.scripted_llm import tools
from tests.unit.composition.test_application_graph_learning_course import (  # noqa: F401  (open_chats is a fixture)
    SLUG, _Chats, _reply, _said, open_chats)
from tests.unit.composition.test_application_graph_learning_runs import _bodies, _course, _Down, _reviews, _sent_call
from tests.unit.web.test_voice_web_call_app import MemoryStore

pytestmark = pytest.mark.slow       # builds and starts the production graph

REVIEW = "tutor_call_review"
LINES = ({"what": "Toy line one", "call_gives": "Toy reason of the line"}, {"what": "Toy line two"})
SHEET = {"call_gives": "Toy aim", "situation": "Toy call scene", "settled": "Toy end", "manner": "Toy manner", "pace": "slow",
         "look_for": [{"id": "G01", "moment": "Toy moment"}]}


async def _planned(chats: _Chats, *lines: Dict[str, Any]) -> None:
    await _course(chats)
    await chats.say(
        "Go on",
        tools(("coaching", {"step": "learning:level_change", "records": [
            {"op": "set", "attribute": "bound_for", "value": "unit_plan", "why": "The next step"}]})),
        tools(("coaching", {"step": "unit_plan", "records": [
            {"op": "plan", "kind": "unit_plan", "for": "u1", "outline": list(lines), "in_force": True,
             "why": "correction: the plan of the unit"}]})),
        tools(("learner_record", {"op": "bind_tutor"})))


async def _rung(chats: _Chats) -> Tuple[str, Dict[str, Any]]:
    """A call set up as `main()` sets it up: what the voice partner was given, and the record of what it opened with."""
    store, app = MemoryStore(), chats.app
    setup = VoiceCallSetupService(store, AsyncMock(), app.agent_factory.get_lelik, digest_key=app.digest_key,
                                  feed=app.call_feed, bound_project=app.call_bound_project)
    await setup.prepare("t1", USER_ID, ACCOUNT_ID, "web", VoiceMode.TUTOR)
    [opening] = [record for record in store.data.values() if OPENING_FIELD in record]
    [given] = [record["instructions"] for record in store.data.values() if "instructions" in record]
    return given, opening


def _block(given: str) -> List[str]:
    return [line.strip() for line in given[given.index(f"{TUTOR_BLOCK_NAME} {{"):].splitlines()]


def _task(block: List[str]) -> str:
    [task] = [line for line in block if line.startswith("task: ")]
    return task


async def test_a_lessons_sheet_waits_in_the_block_and_a_call_kept_unsent_makes_the_next_a_repeat(open_chats):  # noqa: F811
    chats = await open_chats()
    await _planned(chats, *LINES)
    given, opening = await _rung(chats)
    assert "This call is of no lesson" in given and "Toy reason of the line" not in given       # no lesson, so no sheet yet
    assert LessonOpening.from_record(opening[OPENING_FIELD]).sheet is None

    await chats.say("Shall we begin?", tools(("learner_record", {
        "op": "lesson", "action": "open", "call_sheet": SHEET,
        "lesson_plan": {"why": "Toy reason", "parts": [{"name": "toy part", "text": "Toy sentence.", "turns": 5}]}})))
    given, opening = await _rung(chats)
    block = _block(given)
    assert COURSE_BLOCK_FRAMING in given and "This call is of no lesson" not in given
    for said in ("Toy aim", "Toy call scene", "Toy end", "Toy moment"):
        assert said in _task(block)
    assert 'talk: "Toy manner"' in block and 'pace: "slow"' in block
    assert not any(line.startswith("repeat:") for line in block)
    opened = LessonOpening.from_record(opening[OPENING_FIELD]).sheet
    assert opened.line.line == "u1:l1" and opened.lesson not in given

    ended = datetime.now(timezone.utc)
    handoff = build_tutor_call_handoff(store=MemoryStore(), digest_key=chats.app.digest_key,
                                       inbox=chats.app.owner_inbox.service)
    await handoff.call_ended(USER_ID, ACCOUNT_ID, "t1", opening, [
        {"request_text": "Line marker", "response_text": "Partner marker",
         "started_at": (ended - timedelta(minutes=5)).isoformat(), "ended_at": ended.isoformat()}], False)
    block = _block((await _rung(chats))[0])
    assert "Toy call scene" in _task(block) and 'repeat: "yes"' in block
    assert await _reviews(chats) == []


def _queued_for(attempt: int) -> datetime:
    """When the queue is to run the review's try `attempt`."""
    [request] = [r for client in FakeCloudTasksClient.instances
                 for r, body in zip(client.create_task_requests, client.created_bodies())
                 if body["task_type"] == REVIEW and body.get("attempt") == attempt]
    at = request["task"]["schedule_time"]
    return at.ToDatetime(tzinfo=timezone.utc) if hasattr(at, "ToDatetime") else at


async def _marks(chats: _Chats) -> List[Dict[str, Any]]:
    records = (await chats.programmes.evidence_since(USER_ID, SLUG, date.min)).records
    return [dict(r.fields) for r in records if r.evidence_kind == "learning:call_unread"]


async def _refused(chats: _Chats, tries: int) -> List[str]:
    """The newest queued try, `tries` times over, with every model down."""
    await _reviews(chats)
    script, chats.script = chats.script, _Down()
    answers = [(await chats.work(_bodies(REVIEW)[-1]))["status"] for _ in range(tries)]
    chats.script = script
    return answers


async def test_a_call_no_try_could_read_is_tried_at_the_learners_hours_and_then_given_up(
        open_chats, monkeypatch):  # noqa: F811
    chats = await open_chats()
    await _sent_call(chats, monkeypatch)
    assert await _refused(chats, MAX_REVIEW_TRIES) == ["again_later", "again_later", "unread"]
    zone = (await chats.app.user_repo.get_user(USER_ID)).config.timezone
    first_late = _bodies(REVIEW)[-1]
    assert first_late["attempt"] == MAX_REVIEW_TRIES + 1
    # The queue gets a wait in seconds, counted a moment later than the hour was.
    due = local_moment(_queued_for(MAX_REVIEW_TRIES + 1) + timedelta(minutes=1), zone)
    assert due.hour in LATE_HOURS and due.minute < 2
    [request] = await chats.say("Did you hear me?")
    assert "it is tried again by itself, until" in _said(request)

    assert await _refused(chats, LAST_TRY - MAX_REVIEW_TRIES) == ["unread"] * (LAST_TRY - MAX_REVIEW_TRIES)
    assert [body.get("attempt") for body in _bodies(REVIEW)] == [None, *range(2, LAST_TRY + 1)]
    assert (await _marks(chats))[-1]["outcome"] == "given_up"
    [request] = await chats.say("And now?")
    assert "it is not tried again by itself" in _said(request)


async def test_a_call_sent_again_is_read_at_once_and_the_try_still_queued_runs_nothing(
        open_chats, monkeypatch):  # noqa: F811
    chats = await open_chats()
    _, name = await _sent_call(chats, monkeypatch)
    await _refused(chats, MAX_REVIEW_TRIES)
    late = _bodies(REVIEW)[-1]

    assert await chats.app.tutor_calls.send_call_again(USER_ID, name, LessonOpening(SLUG, ()))
    now = _bodies(REVIEW)[-1]
    assert now is not late and now["attempt"] == MAX_REVIEW_TRIES
    chats.requests.clear()
    chats.script.append(_reply("I read it."))
    assert await chats.work(now) == {"status": "reviewed"}
    assert (await _marks(chats))[-1]["outcome"] == "read"

    chats.requests.clear()
    assert await chats.work(late) == {"status": "read_already"} and chats.requests == []
    assert await chats.app.tutor_calls.send_call_again(USER_ID, name, LessonOpening(SLUG, ()))
    assert _bodies(REVIEW)[-1] == now                       # a call that was read gets no new try
    [request] = await chats.say("Thank you")
    assert "was not read to its end" not in _said(request)
