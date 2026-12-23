"""The coaching day task (COACHING_PLATFORM_RFC §5.4.1 steps 1-5, §5.4.5, §5.4.6; P13), `DayTask` with the toy type
over the store kit, the real project and user stores, the real fixed reader and status mirror (its Passport writer
recorded), a recording notifier and a set clock. Each test claims a day as the tick does and runs the task for it.

The toy's ladder is `day.ladder` (3, 9): from the last active day the message is smaller once three full days went
silent, the comeback line comes on day 9, then nothing; from a welcome (itself a silent day) smaller on day 3. A
client with no inbound contact and no ended span has no ladder (the PoC's rule; an open question for the owner)."""
from datetime import timedelta

import pytest

from src.domain.agent import AgentStatus
from src.domain.coaching.day_message_texts import DAY_FRAME, DAY_HEADER
from src.domain.coaching.names import ClaimState
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import NotifyResult
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.day_world import ACCOUNT, DAY, EMPTY, WINDOW, DayWorld

PRACTICE = ("row: practice", "Practice: one balance drill")


@pytest.fixture
def world(kit_db):
    return DayWorld(kit_db)


def _sent(world: DayWorld, on=DAY) -> str:
    return world.claim(on)["state"]


async def test_with_no_registered_type_the_day_task_posts_nothing_and_touches_no_claim(kit_db):
    world = DayWorld(kit_db, registry=EMPTY)
    await world.programme()
    answer, status = await world.run_day()
    assert (answer, status) == ({"skipped": "no_coaching_type"}, 200)
    assert world.notify.calls == [] and world.settled == [] and world.passport.calls == []
    assert _sent(world) == ClaimState.CLAIMED.value


async def test_a_malformed_payload_is_refused(world):
    assert (await world.day_task({"user_id": USER, "slug": SLUG}, {}))[1] == 400
    assert (await world.day_task({"user_id": USER, "slug": SLUG, "day": "toy-day"}, {}))[1] == 400


async def test_the_practice_row_starts_the_projects_own_run_and_the_claim_ends_sent(world):
    await world.programme()
    answer, status = await world.run_day()
    assert (answer, status) == ({"row": "practice", "delivered": True}, 200)
    [call] = world.notify.calls
    assert call["kind"] is NotificationKind.REMINDER and call["project_slug"] == SLUG
    assert call["origin_detail"] == COACHING_DAY_RUN_ORIGIN.removeprefix("background:") == "coaching_day"
    assert call["system_alert"] == DAY_FRAME and call["framing_suffix"] == ""
    assert call["agent_id_override"] == f"smart_response_agent_{USER}" and call["suppress_transient_retry"] is True
    assert call["user_id"] == USER and call["account_id"] == ACCOUNT
    assert call["turn_event"].header == DAY_HEADER and world.notify.lines == PRACTICE
    assert _sent(world) == ClaimState.SENT.value and world.counted() == [SLUG] and world.ensured == [USER]
    [settled] = world.settled
    assert settled.origin == COACHING_DAY_RUN_ORIGIN and settled.record_day == DAY and settled.package == toy.PACKAGE
    assert world.passport.calls == [(USER, SLUG, "active")]         # the status mirror, after the read


async def test_a_redelivered_day_task_posts_nothing_more(world):
    await world.programme()
    await world.run_day()
    again = await world.day_task(world.payload(), {})
    assert again == ({"skipped": "claim_not_waiting"}, 200) and len(world.notify.calls) == 1


async def test_a_client_with_no_inbound_contact_has_no_ladder(world):
    await world.programme()                         # three weeks since the start, no contact ever
    await world.run_day()
    assert world.notify.lines == PRACTICE


@pytest.mark.parametrize("last_contact, lines", [
    (3, PRACTICE),                                                       # two full silent days: full still
    (4, ("row: practice", "Practice smaller: toy item one, toy item two",      # three silent days: smaller
         "smaller message: the client has written nothing for some days")),
    (9, ("row: comeback", "Comeback: one balance drill")),               # the comeback, on day 9
    (10, None),                                                          # quiet past it
])
async def test_the_ladder_counts_from_the_last_inbound_contact(kit_db, last_contact, lines):
    world = DayWorld(kit_db, services=toy.ToyServices(due_items=("toy item one", "toy item two", "toy item three")))
    await world.programme()
    await world.contact(DAY - timedelta(days=last_contact + 2), "call")
    await world.contact(DAY - timedelta(days=last_contact))
    answer, status = await world.run_day()
    assert status == 200 and _sent(world) == ClaimState.SENT.value
    if lines is None:
        assert world.notify.calls == [] and answer == {"skipped": "row nothing"} and world.counted() == []
    else:
        assert world.notify.lines == lines


async def test_the_ladder_from_the_welcome_counts_the_welcome_day_as_silent(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=10), resumes_on=DAY)
    rows = []
    for days in (0, 2, 3, 9, 10):
        world.notify.calls.clear()
        await world.run_day(DAY + timedelta(days=days))
        rows.append(world.notify.lines[0] if world.notify.calls else None)
    assert rows == ["row: welcome", "row: practice", "row: practice", "row: comeback", None]


async def test_an_inbound_contact_after_the_welcome_restarts_the_ladder_from_it(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=10), resumes_on=DAY)
    await world.contact(DAY + timedelta(days=6))
    await world.run_day(DAY + timedelta(days=9))
    assert world.notify.lines == PRACTICE          # nine days from the welcome, three from the contact


async def test_a_paused_programme_with_no_practice_sends_nothing_and_its_status_is_mirrored(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=2))
    answer, _ = await world.run_day()
    assert world.notify.calls == [] and answer == {"skipped": "row nothing"}
    assert world.passport.calls == [(USER, SLUG, "paused")] and _sent(world) == ClaimState.SENT.value


async def test_an_ordinary_pause_with_a_little_practice_gets_the_pause_practice_row(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=2), break_kind="ordinary", practice="a_little")
    await world.run_day()
    assert world.notify.lines == ("row: pause practice", "Pause_practice: one balance drill")


@pytest.mark.parametrize("days_in", [1, 2, 30, 31])
async def test_a_client_who_asked_not_to_be_written_to_gets_nothing_in_the_pause(world, days_in):
    """Also while a little practice stands on the pause: the practice is theirs to do, not the coach's to send."""
    await world.programme()
    await world.pause(DAY - timedelta(days=days_in), break_kind="ordinary", practice="a_little", contact="do_not_write")
    answer, _ = await world.run_day()
    assert world.notify.calls == [] and answer == {"skipped": "row nothing"}
    assert world.counted() == [] and _sent(world) == ClaimState.SENT.value


async def test_a_client_who_may_be_written_to_gets_the_pause_practice(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=2), break_kind="ordinary", practice="a_little", contact="may_write")
    await world.run_day()
    assert world.notify.lines[0] == "row: pause practice"


async def test_an_open_ordinary_pause_gets_its_one_note_on_day_thirty(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=30), break_kind="ordinary")
    await world.run_day()
    assert world.notify.lines[0] == "row: pause note"


async def test_a_stopped_programme_sends_nothing_and_mirrors_stopped(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=1), break_kind="ordinary", span_kind="end")
    await world.run_day()
    assert world.notify.calls == [] and world.passport.calls == [(USER, SLUG, "stopped")]


@pytest.mark.parametrize("message, due, sends", [("off", (), False), ("lighter", (), False),
                                                 ("lighter", ("toy item one",), True)])
async def test_the_clients_daily_message_setting_is_honoured(kit_db, message, due, sends):
    world = DayWorld(kit_db, services=toy.ToyServices(due_items=due))
    await world.programme(daily_message=message)
    await world.run_day()
    assert bool(world.notify.calls) is sends


async def test_under_a_limit_of_one_the_message_carries_the_re_ask_and_a_second_programme_is_refused(world):
    await world.programme(limit=1)
    await world.programme("toy-second", limit=2)
    await world.run_day()
    assert world.notify.lines[-1] == "re-ask: the client's limit is one unprompted message a day"
    second, status = await world.run_day(slug="toy-second")
    assert status == 200 and second == {"skipped": "row practice over the contact limit"}
    assert len(world.notify.calls) == 1 and world.counted() == [SLUG]
    assert _sent(world) == world.claim(DAY, "toy-second")["state"] == ClaimState.SENT.value


async def test_with_no_limit_anywhere_each_open_programme_gets_its_day(world):
    await world.programme()
    await world.programme("toy-second")
    await world.programme("toy-third")
    await world.pause(DAY - timedelta(days=1), break_kind="ordinary", span_kind="end", slug="toy-third")
    for slug in (SLUG, "toy-second", "toy-third"):
        await world.run_day(slug=slug)
    assert [c["project_slug"] for c in world.notify.calls] == [SLUG, "toy-second"]
    assert world.counted() == [SLUG, "toy-second"]


async def test_a_failed_read_answers_500_before_any_turn_and_the_claim_waits_for_the_retry(world, monkeypatch):
    await world.programme()

    async def broken(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.reader, "read", broken)
    answer, status = await world.run_day()
    assert (answer, status) == ({"error": "facts_not_read"}, 500)
    assert world.notify.calls == [] and _sent(world) == ClaimState.CLAIMED.value and world.counted() == []
    monkeypatch.undo()
    retried, status = await world.day_task(world.payload(), {})
    assert status == 200 and retried["row"] == "practice" and _sent(world) == ClaimState.SENT.value


async def test_a_turn_that_never_started_answers_500_and_a_started_one_is_final(world):
    await world.programme()
    world.notify.result = NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error="no channel")
    answer, status = await world.run_day()
    assert (answer, status) == ({"error": "not_delivered"}, 500) and _sent(world) == ClaimState.CLAIMED.value
    world.notify.result = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, sent=True, turn_started=True)
    final, status = await world.day_task(world.payload(), {})
    assert (final, status) == ({"row": "practice", "delivered": False}, 200)
    assert _sent(world) == ClaimState.SENT.value


async def test_a_failed_count_sends_nothing_and_ends_the_day(world, monkeypatch):
    await world.programme()

    async def broken(*args, **kwargs):
        raise RuntimeError("toy count failed")

    monkeypatch.setattr(world.store, "count_client_day", broken)
    answer, status = await world.run_day()
    assert (answer, status) == ({"skipped": "count_failed"}, 200)
    assert world.notify.calls == [] and _sent(world) == ClaimState.SENT.value


async def test_a_failed_settle_is_logged_and_the_day_goes_on(world, monkeypatch):
    await world.programme()

    async def broken(run):
        raise RuntimeError("toy settle failed")

    monkeypatch.setattr(world.day_task, "_settle", broken)
    await world.run_day()
    assert world.notify.lines == PRACTICE


@pytest.mark.parametrize("change, why", [
    ("lock", "user_inactive"), ("archive", "not_a_running_programme"), ("unbind", "not_a_running_programme"),
    ("no_root", "no_programme")])
async def test_a_day_whose_programme_stopped_running_since_the_claim_posts_nothing(world, change, why):
    await world.user()
    await world.project()
    if change != "no_root":
        await world.root()
    await world.availability(window=WINDOW)
    await world.claimed()
    if change == "lock":
        await world.db.collection("users").document(USER).update({"is_active": False})
    elif change == "archive":
        await world.db.collection("eval_projects").document(f"{USER}:{SLUG}").update(
            {"archived": {"outcome": "closed", "archived_at": world.clock()}})
    elif change == "unbind":
        await world.projects.set_bound_channel(USER, SLUG, None)
    answer, status = await world.day_task(world.payload(), {})
    assert (answer, status) == ({"skipped": why}, 200)
    assert world.notify.calls == [] and _sent(world) == ClaimState.SENT.value


@pytest.mark.parametrize("target, name", [
    ("users", "get_user"), ("projects", "get_project"), ("store", "read_root"), ("projects", "list_projects"),
    ("day_task", "_ensure_agents")])
async def test_any_read_before_the_turn_that_fails_answers_500_and_the_retry_sends_the_day(world, monkeypatch,
                                                                                          target, name):
    """R1 (§5.4.1 step 2): every read or call before `notify` fails like the facts read: 500, the claim back at
    `claimed`, nothing posted; the queue's retry then sends the day."""
    await world.programme()

    async def broken(*args, **kwargs):
        raise RuntimeError("toy read failed")

    monkeypatch.setattr(getattr(world, target), name, broken)
    answer, status = await world.run_day()
    assert (answer, status) == ({"error": "not_prepared"}, 500)
    assert world.notify.calls == [] and _sent(world) == ClaimState.CLAIMED.value
    monkeypatch.undo()
    retried, status = await world.day_task(world.payload(), {})
    assert (retried, status) == ({"row": "practice", "delivered": True}, 200)
    assert world.notify.lines == PRACTICE and _sent(world) == ClaimState.SENT.value and world.counted() == [SLUG]
