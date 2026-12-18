"""`TutorCallHandoff`: every bound tutor call is kept in the owner inbox as its own `lesson_call` item and reaches its
Learning project once, from the turns the relay reported, whether the learner asked Lelik during the call, pressed the
button on the call page, or pressed Send in the Cabinet. The world (`tests/support/lesson_call_world.py`) is the real
inbox service, store, type and handoff; the save is recorded at `CallTextFileService.save` with its answer scripted,
and one case runs the real `CallTextFileService` and `TutorCallService` to the posted file."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.call_text_file import CallTextEntry, CallTextFileOutcome
from src.domain.lesson_call import LessonCallTooLarge
from src.domain.owner_inbox import OwnerInboxState
from src.domain.tutor_lesson_opening import OPENING_FIELD
from src.domain.voice_mode import VoiceMode
from src.domain.voice_ticket_keys import call_kind_key
from src.services.call_text_file_service import CallTextFileService
from tests.support.lesson_call_world import (
    ACCOUNT, BOUND, NOW, OPENING, UNBOUND, USER, Files, LessonCallWorld, turns,
)
from tests.support.voice_tickets import DIGEST_KEY
from tests.unit.services.test_call_text_file_service import ProjectTitleLocalization, World
from tests.unit.services.test_tutor_call_service import sending_world

START = NOW - timedelta(minutes=10)


async def _page_ended(world: LessonCallWorld, call_id: str, ticket: str, kind=None) -> None:
    """The web call's hang-up of `call_id`: its call-kind record as `prepare` wrote it, then the page's record."""
    await world.voice.set(call_kind_key(DIGEST_KEY, ticket), BOUND if kind is None else kind, ttl_s=3600)
    await world.handoff.page_call_ended(USER, call_id, ticket)


# ---------------------------------------------------------------------------------------------- kept, one per call

async def test_two_calls_in_a_row_are_two_items_and_neither_overwrites_the_other():
    world = LessonCallWorld()

    await world.ended("t-morning", said="Guten Morgen")
    await world.ended("t-evening", said="Guten Abend")

    morning, evening = await world.item("t-morning"), await world.item("t-evening")
    assert morning is not None and evening is not None and morning.item_id != evening.item_id
    assert [t["request_text"] for t in morning.payload["turns"]][-1] == "Guten Morgen"
    assert [t["request_text"] for t in evening.payload["turns"]][-1] == "Guten Abend"
    assert morning.payload["opening"] == OPENING.to_record() and morning.occurred_at == START
    assert world.files.sent == []                                               # kept, never sent unasked


async def test_a_repeated_report_of_one_call_is_one_item():
    world = LessonCallWorld()

    await world.ended("t1")
    await world.ended("t1")

    assert len(world.inbox.items) == 1


# ---------------------------------------------------------------------------------------------- the call page's button

async def test_the_button_sends_the_call_that_ended_on_its_page_even_when_an_older_unsent_one_waits_and_its_report_is_late():
    # Red first (on main the button claimed whatever record was kept: yesterday's call): the page names its own call.
    world = LessonCallWorld(wait_s=20.0)
    await world.ended("t-yesterday", said="Guten Morgen")                       # an older call, never sent
    await _page_ended(world, "page-tonight", "t-tonight")
    reported = []

    async def report_arrives(_):
        world.now += timedelta(seconds=1)
        if not reported:
            reported.append(True)
            await world.ended("t-tonight", said="Guten Abend")
    world.handoff._sleep = report_arrives

    out = await world.handoff.requested(USER, ACCOUNT, "page-tonight")

    assert out.saved and reported and world.sent_said() == ["Guten Abend"]
    assert (await world.item("t-yesterday")).state is OwnerInboxState.RECEIVED      # still waiting, untouched
    assert (await world.item("t-tonight")).state is OwnerInboxState.DONE


async def test_the_button_sends_from_the_report_once_and_a_second_press_answers_ok_without_a_second_send():
    world = LessonCallWorld()
    await _page_ended(world, "page-1", "t1")
    await world.ended("t1")

    first = await world.handoff.requested(USER, ACCOUNT, "page-1")
    again = await world.handoff.requested(USER, ACCOUNT, "page-1")

    assert first.saved and again.saved
    (request,) = world.files.sent
    assert (request.target, request.mode, request.opening) == ("project", VoiceMode.TUTOR, OPENING)
    assert request.entries == (CallTextEntry("", "Hallo Alex!"), CallTextEntry("Guten Morgen", "Sehr gut."))
    assert request.started == START and request.duration_s == 360.0
    assert world.files.titled == []                                             # a send never asks for the title


async def test_two_presses_at_once_send_the_call_once():
    world = LessonCallWorld()
    await _page_ended(world, "page-1", "t1")
    await world.ended("t1")

    outs = await asyncio.gather(world.handoff.requested(USER, ACCOUNT, "page-1"),
                                world.handoff.requested(USER, ACCOUNT, "page-1"))

    assert len(world.files.sent) == 1
    assert sorted((o.saved, o.reason) for o in outs) in ([(False, "busy"), (True, "")], [(True, ""), (True, "")])


async def test_an_unbound_call_is_not_kept_and_its_button_answers_no_project_at_once():
    world = LessonCallWorld(wait_s=20.0)
    await _page_ended(world, "page-1", "t1", kind=UNBOUND)
    await world.ended("t1", kind=UNBOUND, send=True)
    before = world.now

    out = await world.handoff.requested(USER, ACCOUNT, "page-1")

    assert (out.saved, out.reason) == (False, "no_project") and world.now == before      # no wait
    assert world.inbox.items == {} and world.files.sent == []


@pytest.mark.parametrize("call_id, owner", [(None, USER), ("", USER), ("page-unknown", USER), ("page-1", "u2")],
                         ids=["none", "empty", "unknown", "another-users"])
async def test_a_page_that_names_no_call_of_the_users_is_no_call(call_id, owner):
    world = LessonCallWorld()
    await _page_ended(world, "page-1", "t1")
    await world.ended("t1")

    out = await world.handoff.requested(owner, ACCOUNT, call_id)

    assert (out.saved, out.reason) == (False, "no_call") and world.files.sent == []


async def test_no_report_in_time_is_no_call():
    world = LessonCallWorld(wait_s=3.0)
    await _page_ended(world, "page-1", "t1")

    out = await world.handoff.requested(USER, ACCOUNT, "page-1")

    assert (out.saved, out.reason) == (False, "no_call") and world.files.sent == []


async def test_a_press_while_another_send_holds_the_lock_is_busy_and_sends_nothing():
    world = LessonCallWorld()
    await _page_ended(world, "page-1", "t1")
    await world.ended("t1")
    assert await world.inbox.repo.take_run_lock(USER, "lesson_call", "other", NOW, NOW + timedelta(minutes=5))

    out = await world.handoff.requested(USER, ACCOUNT, "page-1")

    assert (out.saved, out.reason) == (False, "busy") and world.files.sent == []


async def test_the_button_never_raises_on_a_store_failure():
    world = LessonCallWorld()

    async def down(key):
        raise RuntimeError("store down")
    world.voice.get = down

    out = await world.handoff.requested(USER, ACCOUNT, "page-1")

    assert (out.saved, out.reason) == (False, "failed")


async def test_a_hang_up_of_another_mode_records_nothing_and_a_failing_store_never_raises():
    world = LessonCallWorld()
    await _page_ended(world, "page-1", "t1", kind={"call_kind": "web", "mode": "interpreter"})
    assert world.voice.data == {call_kind_key(DIGEST_KEY, "t1"): {"call_kind": "web", "mode": "interpreter"}}

    async def down(key):
        raise RuntimeError("store down")
    world.voice.get = down
    await world.handoff.page_call_ended(USER, "page-2", "t2")                     # logged, never raised


# ---------------------------------------------------------------------------------------------- Lelik's flag

async def test_lelik_asked_to_send_it_sends_this_call_at_once_with_no_model_call_and_the_button_then_answers_ok():
    world = LessonCallWorld()
    await world.ended("t-yesterday", said="Guten Morgen")
    await _page_ended(world, "page-1", "t1")

    await world.ended("t1", said="Guten Abend", send=True)

    assert world.sent_said() == ["Guten Abend"] and world.files.titled == []
    assert (await world.item("t1")).state is OwnerInboxState.DONE
    out = await world.handoff.requested(USER, ACCOUNT, "page-1")
    assert out.saved and len(world.files.sent) == 1


async def test_a_send_asked_during_the_call_that_did_not_go_through_leaves_the_call_new_for_a_later_press():
    world = LessonCallWorld(files=Files(CallTextFileOutcome(saved=False, reason="failed"), CallTextFileOutcome(saved=True)))
    await _page_ended(world, "page-1", "t1")

    await world.ended("t1", send=True)
    assert (await world.item("t1")).state is OwnerInboxState.PENDING
    out = await world.handoff.requested(USER, ACCOUNT, "page-1")

    assert out.saved and len(world.files.sent) == 2


async def test_a_send_to_a_closed_project_is_no_project_and_the_call_stays_new():
    world = LessonCallWorld(files=Files(CallTextFileOutcome(saved=False, reason="no_project")))
    await _page_ended(world, "page-1", "t1")
    await world.ended("t1")

    out = await world.handoff.requested(USER, ACCOUNT, "page-1")

    assert (out.saved, out.reason) == (False, "no_project")
    assert (await world.item("t1")).state is OwnerInboxState.PENDING


# ---------------------------------------------------------------------------------------------- refused reports

async def test_a_call_with_no_text_is_not_kept():
    world = LessonCallWorld()

    await world.handoff.call_ended(USER, ACCOUNT, "t1", BOUND, [{"request_text": "", "response_text": ""}], True)

    assert world.inbox.items == {} and world.files.sent == []


async def test_a_malformed_report_raises_and_keeps_nothing():
    world = LessonCallWorld()

    with pytest.raises(ValueError):
        await world.handoff.call_ended(USER, ACCOUNT, "t1", BOUND, [{"request_text": 1}], False)

    assert world.inbox.items == {} and world.days == []


async def test_an_oversized_call_is_refused_and_still_counts_as_the_learners_day():
    world = LessonCallWorld()
    long_turns = [{"request_text": "Wie geht es dir? " * 400, "response_text": "Gut, danke. " * 400,
                   "started_at": START.isoformat(), "ended_at": NOW.isoformat()}] * 60

    with pytest.raises(LessonCallTooLarge):
        await world.handoff.call_ended(USER, ACCOUNT, "t1", BOUND, long_turns, True)

    assert world.inbox.items == {} and world.files.sent == []
    assert world.days == [(USER, "vokabeln", START)]


# ---------------------------------------------------------------------------------------------- the real send

async def test_the_call_reaches_the_project_as_the_file_of_its_turns_with_its_list_and_start():
    w, sent = World(), sending_world()
    files = CallTextFileService(w.extractor, w.drive, w.notifications, w.users, localization=ProjectTitleLocalization(),
                                language=w.language, now=lambda: NOW, tutor_calls=sent.service)
    world = LessonCallWorld(files=files)
    reported = [
        {"request_text": "", "response_text": "Hola, ¿empezamos?", "started_at": "2026-03-02T09:50:00+00:00",
         "ended_at": "2026-03-02T09:50:04+00:00", "finish_reason": "completed"},
        {"request_text": "Sí, vamos", "response_text": "Muy bien, la primera",
         "started_at": "2026-03-02T09:50:10+00:00", "ended_at": "2026-03-02T09:58:00+00:00",
         "finish_reason": "interrupted"},
    ]

    await world.handoff.call_ended("usr-1", "acc-1", "t1", BOUND, reported, send_requested=True)

    (posted,) = sent.notes.files
    text = posted["data"].decode("utf-8")
    assert "2026-03-02 10:50–10:58" in text                          # Rome time of the reported turns, not "now"
    assert "> Sí, vamos\n\nMuy bien, la primera …" in text and 'W1: "das Haus"' in text
    assert len(sent.tasks.created_bodies()) == 1


# ---------------------------------------------------------------------------------------------- the learner's day

@pytest.mark.parametrize("send_requested", [False, True], ids=["kept", "sent-by-lelik"])
async def test_a_bound_calls_end_records_its_start_on_its_project_whether_or_not_it_is_sent(send_requested):
    world = LessonCallWorld()

    await world.ended("t1", send=send_requested)

    assert world.days == [(USER, "vokabeln", START)]


async def test_a_send_that_failed_during_the_call_still_records_the_day_once():
    world = LessonCallWorld(files=Files(CallTextFileOutcome(saved=False, reason="failed")))

    await world.ended("t1", send=True)

    assert world.days == [(USER, "vokabeln", START)]


@pytest.mark.parametrize("kind_record, reported", [
    (UNBOUND, turns()),                                                   # no project bound
    (None, turns()),                                                      # no call-kind record
    ({**UNBOUND, OPENING_FIELD: {"slug": ""}}, turns()),                  # an unreadable opening
    (BOUND, [{"request_text": "", "response_text": ""}]),                 # nothing was said
], ids=["unbound", "no-record", "unreadable-opening", "no-text"])
async def test_an_unbound_or_empty_call_records_no_day_and_is_not_kept(kind_record, reported):
    world = LessonCallWorld()

    await world.handoff.call_ended(USER, ACCOUNT, "t1", kind_record, reported, send_requested=True)

    assert world.days == [] and world.inbox.items == {}


async def test_without_an_owner_inbox_the_call_is_not_kept_the_day_still_counts_and_the_button_answers_failed():
    from src.services.tutor_call_handoff_service import TutorCallHandoff
    from tests.support.lesson_call_world import MemoryStore
    days = []

    async def call_day(user_id, slug, started):
        days.append(slug)
        return True
    handoff = TutorCallHandoff(MemoryStore(), None, digest_key=DIGEST_KEY, call_day=call_day, now=lambda: NOW)
    await handoff._store.set(call_kind_key(DIGEST_KEY, "t1"), BOUND, ttl_s=60)
    await handoff.page_call_ended(USER, "page-1", "t1")

    await handoff.call_ended(USER, ACCOUNT, "t1", BOUND, turns(), send_requested=True)
    out = await handoff.requested(USER, ACCOUNT, "page-1")

    assert days == ["vokabeln"] and (out.saved, out.reason) == (False, "failed")


async def test_the_call_day_is_the_learners_and_a_failed_write_never_raises(caplog):
    import logging
    from types import SimpleNamespace
    from src.services.tutor_call_service import CallDelivery, TutorCallService

    class Projects:
        def __init__(self, fail=False):
            self.days, self.fail = [], fail

        async def record_call_day(self, user_id, slug, day):
            if self.fail:
                raise RuntimeError("store down")
            self.days.append((user_id, slug, day))
            return True

    class Users:
        async def get_user(self, user_id):
            return SimpleNamespace(config=SimpleNamespace(timezone="Asia/Tokyo"))

    def service(projects):
        return TutorCallService(None, projects, None, None, Users(),  # type: ignore[arg-type]
                                delivery=CallDelivery(None, None, None, 0))  # type: ignore[arg-type]

    late = datetime(2026, 3, 2, 18, 0, tzinfo=timezone.utc)              # the 3rd in Tokyo
    ok = Projects()
    assert await service(ok).record_call_day("u1", "vokabeln", late) is True
    assert ok.days == [("u1", "vokabeln", datetime(2026, 3, 3).date())]
    with caplog.at_level(logging.ERROR):
        assert await service(Projects(fail=True)).record_call_day("u1", "vokabeln", late) is False
    assert "the bound call's day was not recorded" in caplog.text
