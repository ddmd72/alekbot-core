"""What a course's runs and its calls are given in production: the hints whose moment code counts, the certain hint of a run
the course starts itself, a call that measures, and the tries of a sent call's review (COACHING_PLATFORM_RFC §5.5.4,
§5.6.2, §5.7), over the graph `main()` builds with Learning registered as it ships.

Each part has tests of its own, over a registry the test builds. Here the registry, the hooks, the playbook, the call's
feed, the worker's task and its queue are composition's, and a goal project stands beside the course. Every value is a
marker."""
import json
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock

import pytest

from src.composition import playbook_pilot_setup
from src.config.settings import load_settings
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import call_project_filename, render_call_text_file
from src.domain.coaching.cards import MOST_KINDS
from src.domain.coaching.names import RecordKind, SittingStatus
from src.domain.coaching.records import EvidenceRecord, EvidenceSource
from src.domain.coaching.store_calls import CommitNames, CommitWrites, SittingChange
from src.domain.coaching_types.learning.call_measure import HEARD_ALONE
from src.domain.coaching_types.learning.call_unread import mark_of
from src.domain.coaching_types.learning.tutor_call_block import COURSE_MEASURE_FRAMING, TUTOR_BLOCK_NAME
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.exceptions import LLMClientError
from src.domain.llm import LLMRequest
from src.domain.moment_pointer import CURRENT_RULE, KEPT_HEADING
from src.domain.playbook import PlaybookEvent
from src.domain.turn_note_render import KEPT_NOTE_HEADING
from src.domain.voice_mode import VoiceMode
from src.infrastructure.playbook_pilot import PlaybookPilot
from src.services.coaching import day_task, day_tick_task
from src.services.coaching_types.learning.tutor_call_review_task import MAX_REVIEW_TRIES
from src.services.voice_call_setup_service import VoiceCallSetupService
from tests.support.clock_instants import pin_datetime
from tests.support.cloud_tasks_fake import FakeCloudTasksClient
from tests.support.coaching_store_kit import env, value
from tests.support.learning_kit import lesson
from tests.support.prod_graph import ACCOUNT_ID, USER_ID
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.scripted_llm import tools
from tests.unit.coaching_types.learning.test_learning_day import _Judge
from tests.unit.composition.test_application_graph_learning_course import (  # noqa: F401  (open_chats is a fixture)
    CHAT, LEARNING_MODEL, ROOM, SLUG, WINDOW, _Chats, _reply, _said, open_chats)
from tests.unit.web.test_voice_web_call_app import MemoryStore

pytestmark = pytest.mark.slow       # builds and starts the production graph

WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SAID = ("Line marker one", "Line marker three is the longest one")


@pytest.fixture
def begun(monkeypatch) -> List[Tuple[Dict[str, Any], Any]]:
    """What each run's start gave the playbook, and the trace it made of it."""
    seen, begin = [], PlaybookPilot.begin

    async def recorded(self: Any, **given: Any) -> Any:
        trace = await begin(self, **given)
        seen.append((given, trace))
        return trace
    monkeypatch.setattr(PlaybookPilot, "begin", recorded)
    return seen


async def _course(chats: _Chats) -> None:
    await seed_agent_prompt(chats.db, load_settings()["ENVIRONMENT_CONFIG"], "lelik_xai_lesson")
    await chats.send(f"$project {SLUG} learning")
    await chats.say("Mornings, please", tools(("coaching", WINDOW)))


def _bodies(task_type: str) -> List[Dict[str, Any]]:
    return [b for c in FakeCloudTasksClient.instances for b in c.created_bodies() if b["task_type"] == task_type]


async def _reviews(chats: _Chats) -> List[Dict[str, Any]]:
    """The reviews queued of the sent calls: each call is read whole first, and that reading queues its review."""
    reviewed = {body["path"] for body in _bodies("tutor_call_review")}
    for body in _bodies("coaching_call_read"):
        if body["path"] not in reviewed:
            assert await chats.work(body) == {"status": "read"}
    return _bodies("tutor_call_review")


async def _weeks_behind_it(chats: _Chats, today: date) -> None:
    """The course as after a week of lessons and answers, written into its store: seven kinds of fact stand today."""
    def on(day: int) -> date:
        return today + timedelta(days=day)
    store = chats.programmes
    await chats.say("Go on", tools(("coaching", {"step": "unit_plan", "records": [
        {"op": "plan", "kind": "unit_plan", "for": "u1", "outline": [
            {"what": "Toy line one", "practice": "Toy scene one"}, {"what": "Toy line two", "practice": "Toy scene two"}],
         "in_force": True, "why": "correction: the plan of the unit"}]})))
    [root] = [doc for collection in chats.db.cols.values() for doc in collection.docs.values() if "start_on" in doc]
    root["start_on"] = type(root["start_on"])(on(-6).isoformat()) if isinstance(root["start_on"], str) else on(-6)
    for day in (-5, -4):
        done = lesson(on(day), line="u1:l2")
        opened = replace(done, status=SittingStatus.OPEN, closed_at=None, closed_by=None, outcome=None, record={})
        for before, record in ((None, opened), (SittingStatus.OPEN, done)):
            assert await store.sitting_conditional(USER_ID, SLUG, done.envelope.id, before,
                                                   lambda stored, line, new=record: SittingChange(new))
    answers = [(day, "learning:verdict", {"item": item, "skill": skill, "verdict": mark}) for day, item, skill, mark in (
        (-4, "G08", "writing", "right"), (-2, "G08", "speaking", "wrong"), (-3, "G07", "writing", "right"),
        (-2, "G07", "writing", "wrong"), (-1, "G07", "writing", "right"))]
    answers += [(day, "learning:check_task", {"task": "CHK01", "skill": "writing", "score": score, "max": 3})
                for day, score in ((-4, 3), (0, 0))]
    records = [EvidenceRecord(env(f"ev-9{n:02d}", RecordKind.EVIDENCE, on(day), n), kind, fields, EvidenceSource(
        "file_quote" if fields["skill"] == "speaking" else "turn_quote")) for n, (day, kind, fields) in enumerate(answers)]
    records += [value(f"val-9{n:02d}", name, fields, on(day), n, key=key) for n, (day, name, fields, key) in enumerate((
        (-5, "availability", {"value": WEEK}, "sittings"), (-5, "situations", {"text": "Toy counter", "date": on(-1)}, "situ-1"),
        (-5, "learning:item_label", {"value": "shaky", "next_check": on(-3)}, "G06:writing"),
        (-4, "check_progress", {"value": "no_gain"}, None), (-4, "bound_for", {"value": "plateau"}, None)))]
    for record in records:
        await store.commit(USER_ID, SLUG, CommitNames(), lambda reads, new=record: CommitWrites(records=(new,)))


async def test_a_learners_message_brings_the_six_newest_kinds_and_a_goals_none(open_chats, monkeypatch, begun):  # noqa: F811
    judge = _Judge("time-to-judge")
    monkeypatch.setattr(playbook_pilot_setup, "GeminiDecisionRankerAdapter", lambda *args, **kwargs: judge)
    chats = await open_chats()
    await _course(chats)
    await _weeks_behind_it(chats, (await chats.programmes.read_root(USER_ID, SLUG)).start_on)
    begun.clear()
    [request] = await chats.say("Hello again")
    [(given, trace)] = begun
    kinds = [signal.kind for signal in given["signals"]]
    # The seventh, the check that showed no gain, is the oldest of them.
    assert (len(kinds), len(set(kinds)), "learning:no-gain-for-weeks" in kinds) == (MOST_KINDS, MOST_KINDS, False), kinds
    [placed] = [path for path in trace.note_pointers if "time-to-judge" in path]
    text = chats.app.container.playbook_pilot.playbook.get(placed).text
    assert text.strip().splitlines()[-1] in _said(request)
    assert "the check of G06 (writing)" in _said(request)

    await chats.send("$project shed goal-dispatcher", CHAT)
    begun.clear()
    await chats.say("Hello", room=CHAT)
    [(given, trace)] = begun
    assert (given["signals"], given["events"], trace.signals) == ((), (), [])


async def test_a_week_of_silence_brings_its_one_hint_and_no_ranking(open_chats, monkeypatch, begun):  # noqa: F811
    judge = _Judge("time-to-judge")
    monkeypatch.setattr(playbook_pilot_setup, "GeminiDecisionRankerAdapter", lambda *args, **kwargs: judge)
    chats = await open_chats()
    await _course(chats)
    start = (await chats.programmes.read_root(USER_ID, SLUG)).start_on
    for module in (day_tick_task, day_task):
        pin_datetime(monkeypatch, module, datetime.combine(start + timedelta(days=7), time(12), timezone.utc))
    await chats.work({"task_type": "coaching_day_tick"})
    [day] = _bodies("coaching_day")
    begun.clear()
    judge.calls.clear()
    chats.requests.clear()
    chats.script.append(_reply("One small phrase for today."))
    assert (await chats.work(day))["row"] == "comeback"
    [(given, trace)], [request] = begun, chats.requests
    assert given["events"] == (PlaybookEvent.COMEBACK,) and trace.start_settled and judge.calls == []
    assert trace.event_pointers == ["playbook/events/week-of-silence_for_learning-or-learning-assessment.md"]
    assert "The reason cannot be seen from here" in _said(request)


async def _sent_call(chats: _Chats, monkeypatch: pytest.MonkeyPatch) -> Tuple[str, str]:
    """A call of the intake, set up as `main()` sets it up and sent as its button sends it: what the voice partner was
    given, and the name of the call's file."""
    monkeypatch.setattr("slack_sdk.web.async_client.AsyncWebClient.files_upload_v2", AsyncMock(return_value={"ok": True}))
    await _course(chats)
    await chats.say("Speak with me", tools(("coaching", {"step": "learning:level_change", "records": [
        {"op": "set", "attribute": "bound_for", "value": "intake", "why": "The next step"}]})),
        tools(("learner_record", {"op": "bind_tutor"})))
    store, app = MemoryStore(), chats.app
    setup = VoiceCallSetupService(store, AsyncMock(), app.agent_factory.get_lelik, digest_key=app.digest_key,
                                  feed=app.call_feed, bound_project=app.call_bound_project)
    await setup.prepare("t1", USER_ID, ACCOUNT_ID, "web", VoiceMode.TUTOR)
    [opening] = [LessonOpening.from_record(r[OPENING_FIELD]) for r in store.data.values() if OPENING_FIELD in r]
    [given] = [r["instructions"] for r in store.data.values() if "instructions" in r]
    started, entries = datetime.now(timezone.utc), [CallTextEntry(line, "Partner marker") for line in SAID]
    name = call_project_filename(started, entries)
    sent = await app.tutor_calls.send_call(USER_ID, ACCOUNT_ID, render_call_text_file("Toy call", started, 60, "", entries),
                                           name, "Toy call", opening)
    assert sent.saved, sent
    return given, name


class _Down:
    """The models of a run, each refusing it."""

    def popleft(self) -> Any:
        raise LLMClientError("toy refusal", http_status=400)

    def __len__(self) -> int:
        return 0


async def test_a_call_of_the_intake_measures_and_a_review_that_fails_three_times_leaves_its_mark(
        open_chats, monkeypatch):  # noqa: F811
    chats = await open_chats()
    given, name = await _sent_call(chats, monkeypatch)
    block = given[given.index(f"{TUTOR_BLOCK_NAME} {{"):]
    assert COURSE_MEASURE_FRAMING in given and f'task: "{HEARD_ALONE}' in block and 'measure: "intake"' in block

    await _reviews(chats)
    script, chats.script = chats.script, _Down()
    answers = [await chats.work(_bodies("tutor_call_review")[-1]) for _ in range(MAX_REVIEW_TRIES)]
    assert [answer["status"] for answer in answers] == ["again_later", "again_later", "unread"]
    # The third failure marks the call and queues the first of the late tries, on the learner's hours (`call_tries`).
    assert [body.get("attempt") for body in _bodies("tutor_call_review")] == [None, 2, 3, MAX_REVIEW_TRIES + 1]
    [mark] = (await chats.programmes.evidence_since(USER_ID, SLUG, date.min)).records
    assert (mark.evidence_kind, mark.answer_text) == ("learning:call_unread", SAID[1])
    assert mark.source.file.endswith(name)
    stands = mark_of(mark)
    assert not stands.is_read and not stands.outcome and stands.until is not None       # unread, and tried on by itself
    chats.script = script
    [request] = await chats.say("Did you hear me?")
    assert "was not read to its end" in _said(request) and "it is tried again by itself, until" in _said(request)


async def test_the_report_of_a_call_brings_its_one_hint_and_the_scale_of_what_it_measured(
        open_chats, monkeypatch, begun):  # noqa: F811
    chats = await open_chats()
    await _sent_call(chats, monkeypatch)
    [review] = await _reviews(chats)
    begun.clear()
    chats.requests.clear()
    chats.script.extend([tools(("learner_record", {"op": "lesson", "action": "record", "evidence": [
        {"kind": "sample", "quote": SAID[0], "fields": {"skill": "speaking", "help": "alone"}}]})), _reply("I read it.")])
    assert await chats.work(review) == {"status": "reviewed"}
    [(started, trace)], request = begun, chats.requests[0]
    assert started["events"] == (PlaybookEvent.CALL_REPORT,)
    assert trace.event_pointers == ["playbook/events/call-report-in_for_learning-or-learning-assessment.md"]
    assert "This call's task was a measure" in _said(request) and "load the coach-intake skill too" in _said(request)
    kinds = [record.evidence_kind for record in (await chats.programmes.evidence_since(USER_ID, SLUG, date.min)).records]
    assert "learning:sample" in kinds and "learning:call_unread" not in kinds
    assert "I read it." in "\n".join(chats.posted[ROOM].texts)


async def test_a_courses_hints_stay_in_the_talk_and_a_goals_do_not(open_chats, monkeypatch, begun):  # noqa: F811
    """`TypeDescriptor.hints_stay` from the registered type to the stored turn and back, over the production graph."""
    judge = _Judge("time-to-judge")
    monkeypatch.setattr(playbook_pilot_setup, "GeminiDecisionRankerAdapter", lambda *args, **kwargs: judge)
    chats = await open_chats()
    await _course(chats)
    await _weeks_behind_it(chats, (await chats.programmes.read_root(USER_ID, SLUG)).start_on)
    requests = [(await chats.say(words))[0] for words in ("Hello again", "And now this", "One more")]

    def kept(request):
        return [p.text for m in request.messages for p in m.parts if p.text and KEPT_HEADING in p.text]
    assert "the check of G06 (writing)" in _said(requests[0]) and CURRENT_RULE in _said(requests[0])
    before, after = kept(requests[1]), kept(requests[2])
    assert before and "the check of G06 (writing)" in before[-1] and after[:len(before)] == before
    cut = len(requests[1].messages) - 1
    assert [[p.text for p in m.parts] for m in requests[2].messages[:cut]] == [
        [p.text for p in m.parts] for m in requests[1].messages[:cut]]

    await chats.send("$project shed goal-dispatcher", CHAT)
    for words in ("Hello", "And now this"):
        [request] = await chats.say(words, room=CHAT)
        assert kept(request) == [] and CURRENT_RULE not in _said(request)
    assert {name.rsplit("/", 2)[-2] for name in chats.db.cols if name.endswith("/turn_hints")} == {f"{USER_ID}:{SLUG}"}


async def test_the_next_unit_is_planned_after_the_reply_by_a_run_that_posts_nothing(open_chats):  # noqa: F811
    """The plan run (§5.4.8) from the chat that made it due, through the worker's task, to the plan in the store."""
    chats = await open_chats()
    await _course(chats)
    assert _bodies("coaching_plan_run") == []
    await chats.say("Go on", tools(("coaching", {"step": "learning:level_change", "records": [
        {"op": "set", "attribute": "bound_for", "value": "unit_plan", "why": "The next step"}]})))
    [task] = _bodies("coaching_plan_run")
    assert (task["user_id"], task["slug"]) == (USER_ID, SLUG)

    posted = [text for channel in chats.posted.values() for text in channel.texts]
    chats.requests.clear()
    chats.script.extend([tools(("coaching", {"step": "unit_plan", "records": [
        {"op": "plan", "kind": "unit_plan", "for": "u1", "outline": [{"what": "Toy line one", "practice": "Toy scene one"}],
         "in_force": True, "why": "correction: the plan of the unit"}]})), _reply("Nobody reads this.")])
    assert await chats.work(task) == {"planned": "unit"}
    assert chats.requests[0].model_name == LEARNING_MODEL
    assert "due: the plan of the unit that comes next" in _said(chats.requests[0])
    assert [text for channel in chats.posted.values() for text in channel.texts] == posted
    [request] = await chats.say("Hello again")
    assert "Toy line one" in "\n".join([str(request.system_instruction), _said(request)])
    assert "Nobody reads this." not in str(request.messages) and len(_bodies("coaching_plan_run")) == 1


def _noted(n: int) -> Any:
    """A reply with the note its answer format asks for."""
    return tools(("deliver_response", {"response": json.dumps(
        {"full_response": "Understood.", "response_summary": "Said.", "rich_content": None, "link_list": [],
         "reply_purpose": f"toy purpose {n}", "expected_answer": f"toy answer {n}", "next_step": f"toy step {n}"})}))


async def test_a_course_keeps_each_replys_note_and_its_hints_in_the_talk_and_a_goal_keeps_neither(
        open_chats, monkeypatch):  # noqa: F811
    """The set of types whose talk keeps them is the registry's own (`TypeDescriptor.hints_stay`): from the reply to the
    stored document and back. The latest note is not shown twice in a course; a goal shows it beside the message alone."""
    judge = _Judge("time-to-judge")
    monkeypatch.setattr(playbook_pilot_setup, "GeminiDecisionRankerAdapter", lambda *args, **kwargs: judge)
    chats = await open_chats()
    await _course(chats)
    await _weeks_behind_it(chats, (await chats.programmes.read_root(USER_ID, SLUG)).start_on)

    async def talk(room: str) -> LLMRequest:
        for n, words in enumerate(("Hello again", "And now this", "One more")):
            chats.script.append(_noted(n))
            assert "Understood." in await chats.send(words, room)
        [request] = chats.requests
        return request

    def everything(request: LLMRequest) -> str:
        return "\n".join(p.text or "" for m in request.messages for p in m.parts)
    course = everything(await talk(ROOM))
    assert course.count(KEPT_NOTE_HEADING) == 2 and KEPT_HEADING in course
    assert [course.count(f"toy purpose {n}") for n in (0, 1)] == [1, 1]
    assert course.index("toy purpose 0") < course.index(KEPT_HEADING) < course.index("toy purpose 1")

    await chats.send("$project shed goal-dispatcher", CHAT)
    goal = everything(await talk(CHAT))
    assert KEPT_NOTE_HEADING not in goal and KEPT_HEADING not in goal
    assert [goal.count(f"toy purpose {n}") for n in (0, 1)] == [0, 1]
    kept = {name.rsplit("/", 2)[-2] for name in chats.db.cols if name.endswith("/turn_hints")}
    assert kept == {f"{USER_ID}:{SLUG}"}
