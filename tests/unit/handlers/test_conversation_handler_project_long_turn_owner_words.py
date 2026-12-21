"""A project owner's long turn that ends with no answer (failed, cancelled or lost) keeps his words as HIS turn
(PROJECT_CHANNELS_RFC §5.3, LONG_RUNNING_TURNS_RFC §5.6): an owner turn left unanswered for `long_turn`, never his
words quoted inside a late system note. A note is the system's voice: the session would replay his words as the
system's, and the fold would read them as no owner turn, so a decision resting on them could not be grounded.

The world is `test_conversation_handler_project_mode`'s, with its long-turn set-up (`TestLongTurnLateAnswer`)."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock

from src.domain.agent import AgentResponse
from src.domain.long_turn import RetryVerdict
from src.domain.project import UNANSWERED_LONG_TURN, TurnKind
from tests.unit.handlers import test_conversation_handler_project_mode as project_mode
from tests.unit.handlers.test_conversation_handler_project_mode import (  # noqa: F401
    OWNER, OWN, SLUG, _LateChannel, turn_context, world,
)

_long_turns = project_mode.TestLongTurnLateAnswer._long_turns   # not imported by name: pytest would collect the class


async def test_a_failed_long_turn_stores_the_owners_words_as_his_unanswered_turn(world):  # noqa: F811
    await world.bind()
    _long_turns(world, AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down"))
    channel = _LateChannel()
    await world.handler.handle_message(turn_context(OWN, turn_id="slack:E2", event_time=100.1), channel)

    [turn] = await world.turns()
    assert (turn.kind, turn.turn_id, turn.text, turn.unanswered, turn.answer) == (
        TurnKind.OWNER, "slack:E2", OWN, UNANSWERED_LONG_TURN, "")
    assert channel.sent                                    # the owner is still told the turn failed


async def test_a_lost_long_turn_stores_the_owners_words_as_his_unanswered_turn(world):  # noqa: F811
    await world.bind()
    _long_turns(world, AgentResponse.failure(task_id="t1", agent_id="smart", error="unused"))
    world.handler._long_turns.check_retry = AsyncMock(return_value=RetryVerdict.STALE)
    channel = _LateChannel()
    await world.handler.handle_message(turn_context(OWN, turn_id="slack:E3", event_time=100.1), channel)

    [turn] = await world.turns()
    assert (turn.kind, turn.turn_id, turn.text, turn.unanswered) == (TurnKind.OWNER, "slack:E3", OWN,
                                                                     UNANSWERED_LONG_TURN)
    assert channel.sent


async def test_an_unanswered_long_turn_moves_the_open_learning_sessions_last_learner_turn(world):  # noqa: F811
    from src.domain.learning_session import LearningSessionChange, new_session

    await world.bind()
    long_ago = datetime(2020, 1, 1, tzinfo=timezone.utc)
    opened = new_session("a check", "the garden shed plan needs numbers", ["ask", "answer"], "G01", long_ago)
    assert await world.projects.open_learning_session(OWNER, SLUG, opened) is LearningSessionChange.APPLIED
    _long_turns(world, AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down"))
    before = datetime.now(timezone.utc)

    await world.handler.handle_message(turn_context(OWN, turn_id="slack:E2", event_time=100.1), _LateChannel())

    project = await world.projects.get_project(OWNER, SLUG)
    assert project.learning_session.last_learner_turn_at >= before


# --- the run's start mark travels with the unanswered turn -----------------------------------------------------------

async def _open_session_at(w, started):
    from src.domain.learning_session import new_session
    session = new_session("first meeting with a grammar form", "the garden group meeting needs questions",
                          ["task", "explain"], "G09c", started)
    await w.store.open_learning_session(OWNER, project_mode.SLUG, session)


async def _last_learner_turn(w):
    project = await w.projects.get_project(OWNER, project_mode.SLUG)
    assert project is not None and project.learning_session is not None
    return project.learning_session.last_learner_turn_at


async def test_a_failed_long_turn_moves_an_open_learning_sessions_last_learner_turn(world):  # noqa: F811
    from datetime import datetime, timedelta, timezone
    await world.bind()
    long_ago = datetime.now(timezone.utc) - timedelta(days=2)
    await _open_session_at(world, long_ago)
    _long_turns(world, AgentResponse.failure(task_id="t1", agent_id="smart", error="provider down"))
    await world.handler.handle_message(turn_context(OWN, turn_id="slack:E4", event_time=100.1), _LateChannel())

    assert await _last_learner_turn(world) > long_ago + timedelta(days=1)


async def test_a_cancelled_long_turn_moves_an_open_learning_sessions_last_learner_turn(world):  # noqa: F811
    from datetime import datetime, timedelta, timezone
    await world.bind()
    long_ago = datetime.now(timezone.utc) - timedelta(days=2)
    await _open_session_at(world, long_ago)
    _long_turns(world, AgentResponse.failure(task_id="t1", agent_id="smart", error="unused"))
    world.handler._long_turns.heartbeat = AsyncMock(return_value=True)      # the owner pressed cancel
    await world.handler.handle_message(turn_context(OWN, turn_id="slack:E5", event_time=100.1), _LateChannel())

    [turn] = await world.turns()
    assert turn.unanswered == UNANSWERED_LONG_TURN
    assert await _last_learner_turn(world) > long_ago + timedelta(days=1)
