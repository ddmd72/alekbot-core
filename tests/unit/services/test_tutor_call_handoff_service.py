"""`TutorCallHandoff`: a tutor call reaches its Learning project once, from the turns the relay reported, whether the
learner asked Lelik during the call or pressed the button after it. The voice store is the in-memory store with the
port's semantics (`get_and_delete` claims); the save is recorded at `CallTextFileService.save`, its answer scripted,
and one case runs the real `CallTextFileService` and `TutorCallService` to the posted file."""
import asyncio
from datetime import datetime, timezone

import pytest

from src.domain.call_text_file import CallTextEntry, CallTextFileOutcome
from src.domain.tutor_call_block import MustSayWord
from src.domain.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.voice_mode import VoiceMode
from src.services.call_text_file_service import CallTextFileService
from src.services.tutor_call_handoff_service import TutorCallHandoff
from tests.support.voice_tickets import DIGEST_KEY
from tests.unit.services.test_call_text_file_service import ProjectTitleLocalization, World
from tests.unit.services.test_tutor_call_service import sending_world
from tests.unit.web.test_voice_web_call_app import MemoryStore

OPENING = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),))
BOUND = {"call_kind": "web", "mode": "tutor", OPENING_FIELD: OPENING.to_record()}
UNBOUND = {"call_kind": "web", "mode": "tutor"}
TURNS = [
    {"request_text": "", "response_text": "Hola, ¿empezamos?", "started_at": "2026-03-02T09:50:00+00:00",
     "ended_at": "2026-03-02T09:50:04+00:00", "finish_reason": "completed"},
    {"request_text": "Sí, vamos", "response_text": "Muy bien, la primera", "started_at": "2026-03-02T09:50:10+00:00",
     "ended_at": "2026-03-02T09:58:00+00:00", "finish_reason": "interrupted"},
]
ENTRIES = (CallTextEntry("", "Hola, ¿empezamos?"), CallTextEntry("Sí, vamos", "Muy bien, la primera", interrupted=True))
NOW = datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc)


class Files:
    """`CallTextFileService.save`, recorded, its answers scripted in order (the last one repeats)."""

    def __init__(self, *outcomes: CallTextFileOutcome):
        self.outcomes = list(outcomes) or [CallTextFileOutcome(saved=True)]
        self.sent: list = []

    async def save(self, user_id, account_id, request):
        self.sent.append((user_id, account_id, request))
        return self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]


def _handoff(store, files, wait_s=0.0, sleep=None):
    async def no_wait(_):
        return None
    return TutorCallHandoff(store, files, digest_key=DIGEST_KEY, wait_s=wait_s, poll_s=0.01, now=lambda: NOW,
                            sleep=sleep or no_wait)


async def test_a_kept_call_is_sent_by_the_button_once_from_its_turns_with_its_opening_and_start():
    store, files = MemoryStore(), Files()
    handoff = _handoff(store, files)

    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=False)
    assert files.sent == []                                          # kept, not sent
    out = await handoff.requested("u1", "a1")
    again = await handoff.requested("u1", "a1")

    assert out.saved and again.saved
    ((user_id, account_id, request),) = files.sent                   # one send for two presses
    assert (user_id, account_id, request.target, request.mode) == ("u1", "a1", "project", VoiceMode.TUTOR)
    assert request.entries == ENTRIES and request.opening == OPENING
    assert request.started == datetime(2026, 3, 2, 9, 50, tzinfo=timezone.utc) and request.duration_s == 480.0


async def test_lelik_asked_to_send_it_sends_at_the_report_and_the_button_answers_ok_without_a_second_send():
    store, files = MemoryStore(), Files()
    handoff = _handoff(store, files)

    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=True)
    assert len(files.sent) == 1 and files.sent[0][2].entries == ENTRIES

    first, second = await handoff.requested("u1", "a1"), await handoff.requested("u1", "a1")

    assert first.saved and second.saved and len(files.sent) == 1


async def test_a_button_pressed_before_the_report_waits_for_it_then_sends():
    store, files = MemoryStore(), Files()
    reported: list = []

    async def report_arrives(_):
        if not reported:
            reported.append(True)
            await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=False)
    handoff = _handoff(store, files, wait_s=20.0, sleep=report_arrives)

    out = await handoff.requested("u1", "a1")

    assert out.saved and reported and [r.entries for _, _, r in files.sent] == [ENTRIES]


async def test_two_presses_at_once_send_the_call_once():
    store, files = MemoryStore(), Files()

    async def tick(_):
        await asyncio.sleep(0)
    handoff = _handoff(store, files, wait_s=5.0, sleep=tick)
    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=False)

    outs = await asyncio.gather(handoff.requested("u1", "a1"), handoff.requested("u1", "a1"))

    assert all(o.saved for o in outs) and len(files.sent) == 1


async def test_no_report_in_time_is_no_call():
    files = Files()

    out = await _handoff(MemoryStore(), files).requested("u1", "a1")

    assert (out.saved, out.reason) == (False, "no_call") and files.sent == []


@pytest.mark.parametrize("kind_record", [UNBOUND, None, {**UNBOUND, OPENING_FIELD: {"slug": ""}}],
                         ids=["unbound", "no-record", "unreadable-opening"])
async def test_a_call_without_a_bound_project_is_no_project_and_nothing_is_sent(kind_record):
    store, files = MemoryStore(), Files()
    handoff = _handoff(store, files)

    await handoff.call_ended("u1", "a1", kind_record, TURNS, send_requested=True)
    out = await handoff.requested("u1", "a1")

    assert (out.saved, out.reason) == (False, "no_project") and files.sent == []


async def test_a_send_that_did_not_go_through_is_kept_and_the_next_press_sends_it():
    store, files = MemoryStore(), Files(CallTextFileOutcome(saved=False, reason="failed"), CallTextFileOutcome(saved=True))
    handoff = _handoff(store, files)
    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=False)

    first = await handoff.requested("u1", "a1")
    second = await handoff.requested("u1", "a1")

    assert (first.saved, first.reason) == (False, "failed") and second.saved and len(files.sent) == 2


async def test_a_send_asked_during_the_call_that_did_not_go_through_waits_for_the_button():
    store, files = MemoryStore(), Files(CallTextFileOutcome(saved=False, reason="failed"), CallTextFileOutcome(saved=True))
    handoff = _handoff(store, files)

    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=True)
    out = await handoff.requested("u1", "a1")

    assert out.saved and len(files.sent) == 2


async def test_a_call_with_no_text_is_not_kept_and_the_previous_call_is_no_longer_the_last():
    store, files = MemoryStore(), Files()
    handoff = _handoff(store, files)
    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=False)

    await handoff.call_ended("u1", "a1", BOUND, [{"request_text": "", "response_text": ""}], send_requested=True)
    out = await handoff.requested("u1", "a1")

    assert out.reason == "no_call" and files.sent == []


async def test_a_malformed_report_raises_and_keeps_nothing():
    store = MemoryStore()

    with pytest.raises(ValueError):
        await _handoff(store, Files()).call_ended("u1", "a1", BOUND, [{"request_text": 1}], send_requested=False)

    assert store.data == {}


async def test_the_button_never_raises_on_a_store_failure():
    store = MemoryStore()

    async def down(key):
        raise RuntimeError("store down")
    store.get = down

    out = await _handoff(store, Files()).requested("u1", "a1")

    assert (out.saved, out.reason) == (False, "failed")


async def test_the_call_reaches_the_project_as_the_file_of_its_turns_with_its_list_and_start():
    w, sent = World(), sending_world()
    files = CallTextFileService(w.extractor, w.drive, w.notifications, w.users, localization=ProjectTitleLocalization(),
                                language=w.language, now=lambda: NOW, tutor_calls=sent.service)
    handoff = _handoff(MemoryStore(), files)

    await handoff.call_ended("usr-1", "acc-1", BOUND, TURNS, send_requested=True)

    (posted,) = sent.notes.files
    text = posted["data"].decode("utf-8")
    assert "2026-03-02 10:50–10:58" in text                          # Rome time of the reported turns, not "now"
    assert "> Sí, vamos\n\nMuy bien, la primera …" in text and 'W1: "das Haus"' in text
    assert len(sent.tasks.created_bodies()) == 1


class CallDays:
    """The bound call day recorder (`TutorCallService.record_call_day`), recorded."""

    def __init__(self) -> None:
        self.recorded: list = []

    async def __call__(self, user_id, slug, started):
        self.recorded.append((user_id, slug, started))
        return True


STARTED = datetime(2026, 3, 2, 9, 50, tzinfo=timezone.utc)


@pytest.mark.parametrize("send_requested", [False, True], ids=["kept", "sent-by-lelik"])
async def test_a_bound_calls_end_records_its_start_on_its_project_whether_or_not_it_is_sent(send_requested):
    days = CallDays()
    handoff = TutorCallHandoff(MemoryStore(), Files(), digest_key=DIGEST_KEY, call_day=days, now=lambda: NOW)

    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=send_requested)

    assert days.recorded == [("u1", "vokabeln", STARTED)]


async def test_a_send_that_failed_during_the_call_still_records_the_day_once():
    days = CallDays()
    handoff = TutorCallHandoff(MemoryStore(), Files(CallTextFileOutcome(saved=False, reason="failed")),
                               digest_key=DIGEST_KEY, call_day=days, now=lambda: NOW)

    await handoff.call_ended("u1", "a1", BOUND, TURNS, send_requested=True)

    assert days.recorded == [("u1", "vokabeln", STARTED)]


@pytest.mark.parametrize("kind_record, turns", [
    (UNBOUND, TURNS),                                                    # no project bound
    (BOUND, [{"request_text": "", "response_text": ""}]),                # nothing was said
], ids=["unbound", "no-text"])
async def test_an_unbound_or_empty_call_records_no_day(kind_record, turns):
    days = CallDays()
    handoff = TutorCallHandoff(MemoryStore(), Files(), digest_key=DIGEST_KEY, call_day=days, now=lambda: NOW)

    await handoff.call_ended("u1", "a1", kind_record, turns, send_requested=False)

    assert days.recorded == []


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
