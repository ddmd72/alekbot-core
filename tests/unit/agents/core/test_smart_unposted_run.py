"""A run made for its own work alone (`notify(post=False)`; a coaching programme's plan run is one), over the real path:
the notifier starts Smart in the project's channel, nothing of what it answers is sent or stored, its note is what the
project's next run is shown, and the request it sends keeps the project's cached prefix."""
from src.domain.agent import AgentStatus
from src.domain.notification_kind import NotificationKind
from tests.unit.agents.core.test_smart_project_cache_prefix import (  # noqa: F401  (the `world` fixture)
    OWN, PARTS, _own, _texts, world,
)
from tests.unit.agents.core.test_smart_silent_run_note import (  # noqa: F401  (the `room` fixture)
    RUN, SILENT, _silence, _silent_part, room,
)

SAID = {"full_response": "The plan of the shed is made.", "response_summary": "the plan is made", **SILENT}


async def test_whatever_it_answers_nothing_is_sent_or_stored_and_its_note_reaches_the_next_reply(room):  # noqa: F811
    await room.world.turn(OWN[0], PARTS[0])
    before = await room.project()
    result, _ = await room.fire(SAID, RUN, post=False)
    assert (result.delivered, result.sent, result.turn_started) == (False, False, True)
    assert result.agent_status is AgentStatus.SUCCESS and room.channels.sent == []
    assert [t.text for t in await room.turns()] == [OWN[0]] and await room.project() == before
    _, request = await room.world.turn(OWN[1], PARTS[1])
    assert SILENT["next_step"] in _silent_part(request).text
    assert SAID["full_response"] not in repr([_texts(m) for m in request.messages])


async def test_it_may_end_with_no_answer_whatever_its_kind(room):  # noqa: F811
    await room.world.turn(OWN[0], PARTS[0])
    result, _ = await _silence(room, kind=NotificationKind.EXTERNAL_TASK, post=False)
    assert not result.sent and room.channels.sent == []
    assert (await room.silent_note()).next_step == SILENT["next_step"]


async def test_a_run_that_is_posted_is_posted_as_before(room):  # noqa: F811
    await room.world.turn(OWN[0], PARTS[0])
    result, _ = await room.fire(SAID, RUN)
    assert result.delivered and result.sent and len(room.channels.sent) == 1
    assert len(await room.turns()) == 2 and await room.silent_note() is None


async def test_it_keeps_the_projects_cached_prefix(room):  # noqa: F811
    _, first = await room.world.turn(OWN[0], PARTS[0])
    _, unposted = await room.fire(SAID, RUN, post=False)
    _, second = await room.world.turn(OWN[1], PARTS[1])
    cut = len(first.messages) - 1
    for later in (unposted, second):
        assert later.system_instruction == first.system_instruction and later.tools == first.tools
        assert [_texts(m) for m in later.messages[:cut]] == [_texts(m) for m in first.messages[:cut]]
        assert _texts(later.messages[cut]) == _own(first.messages[cut])
