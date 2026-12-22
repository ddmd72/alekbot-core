"""The reminders gate (COACHING_PLATFORM_RFC §5.4.7, hook 4; P13), `ReminderGate.decide` over the store kit and the
real project and user stores: a reminder of a coaching project is held when the project is closed or unbound, or when
the programme is paused or stopped today and the reminder was made before the span's first day; every other fire runs,
and with no registered type the gate reads nothing."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.agent_note import AgentNote
from src.domain.coaching_hooks import GateAnswer
from src.services.coaching.reminder_gate import ReminderGate
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.day_world import DAY, EMPTY, MORNING, DayWorld


def _note(slug=SLUG, made=MORNING - timedelta(days=5)) -> AgentNote:
    return AgentNote(note_id="note-1", user_id=USER, text="toy reminder", instruction="toy reminder text",
                     created_at=made, due=MORNING, project_slug=slug)


def _gate(world: DayWorld) -> ReminderGate:
    return ReminderGate(world.projects, world.users, world.store, world.registry)


@pytest.fixture
def world(kit_db):
    return DayWorld(kit_db)


async def test_with_no_registered_type_every_fire_runs_and_nothing_is_read(kit_db):
    world = DayWorld(kit_db, registry=EMPTY)
    await world.programme()
    await world.pause(DAY - timedelta(days=2))
    world.kit.meter.take()
    assert await _gate(world).decide(_note(), MORNING) is GateAnswer.RUN
    assert world.kit.meter.take() == 0


async def test_a_note_of_no_project_another_type_or_a_missing_project_runs(world):
    await world.programme()
    await world.project("toy-goal", template="goal")
    gate = _gate(world)
    assert await gate.decide(_note(slug=None), MORNING) is GateAnswer.RUN
    assert await gate.decide(_note(slug="toy-goal"), MORNING) is GateAnswer.RUN
    assert await gate.decide(_note(slug="toy-gone"), MORNING) is GateAnswer.RUN


async def test_a_closed_or_unbound_coaching_project_holds_every_reminder(world):
    await world.user()
    await world.project("toy-closed", archived=True)
    await world.project("toy-unbound", bound=None)
    gate = _gate(world)
    assert await gate.decide(_note(slug="toy-closed"), MORNING) is GateAnswer.HOLD
    assert await gate.decide(_note(slug="toy-unbound"), MORNING) is GateAnswer.HOLD


@pytest.mark.parametrize("span_kind, break_kind", [("pause", "toy:travel"), ("end", "ordinary")])
async def test_while_paused_or_stopped_a_reminder_made_before_the_span_is_held_one_made_during_it_runs(
        world, span_kind, break_kind):
    await world.programme()
    await world.pause(DAY - timedelta(days=2), span_kind=span_kind, break_kind=break_kind)
    gate = _gate(world)
    assert await gate.decide(_note(made=MORNING - timedelta(days=3)), MORNING) is GateAnswer.HOLD
    assert await gate.decide(_note(made=MORNING - timedelta(days=2)), MORNING) is GateAnswer.RUN
    naive = (MORNING - timedelta(days=3)).replace(tzinfo=None)      # a stored naive instant reads as UTC
    assert await gate.decide(_note(made=naive), MORNING) is GateAnswer.HOLD


async def test_an_active_programme_and_a_pause_that_ended_run_every_reminder(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=9), ended_on=DAY - timedelta(days=1))
    assert await _gate(world).decide(_note(made=MORNING - timedelta(days=20)), MORNING) is GateAnswer.RUN


async def test_a_stopped_programme_opened_again_runs_every_reminder(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=9), span_kind="end", break_kind="ordinary", resumes_on=DAY)
    assert await _gate(world).decide(_note(made=MORNING - timedelta(days=20)), MORNING) is GateAnswer.RUN


async def test_the_span_start_is_compared_in_the_clients_day_cut_at_four(world):
    await world.programme()
    await world.pause(DAY)
    # 01:30 Berlin on DAY is still the client day before it (the cut is 04:00): made before the span, held.
    late_night = datetime(2027, 3, 8, 0, 30, tzinfo=timezone.utc)
    assert await _gate(world).decide(_note(made=late_night), MORNING) is GateAnswer.HOLD
    assert await _gate(world).decide(_note(made=MORNING - timedelta(hours=1)), MORNING) is GateAnswer.RUN
