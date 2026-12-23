"""`TutorCallService`: a tutor call's block from the bound Learning project, and the call sent to that project (posted in
its channel, kept in its workspace, its review queued as a `tutor_call_review` worker task). Fakes with semantics for
the workspace (the real `WorkspaceService` over the in-memory store), the project store and the queue (the real
`GcpTaskQueue` over the Cloud Tasks fake that refuses a used task name); the Slack upload is recorded at the
notification service's boundary, its answer scripted, and so is any run (the route starts none). The review run itself:
`test_tutor_call_review_task.py`."""
import hashlib
import json
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Dict, Optional

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.agent import AgentStatus
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_course import CallCourse
from src.domain.coaching_types.learning.call_word_lists import NEXT_UNREAD
from src.domain.coaching_types.learning.kept_call import CallTask, task_of
from src.domain.coaching_types.learning.learner_record_write import write_learner_record
from src.domain.notify_result import NotifyResult
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.voice_mode import VoiceMode
from src.domain.voice_pace import VoicePace
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_call_review_texts import MUST_SAY_HEADING, with_must_say
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.coaching_types.learning.voice_learnt_phrases import LEARNT_FIELD, LEARNT_PHRASES
from src.domain.coaching_types.learning.word_lists import NextUp
from src.services.coaching_types.learning.tutor_call_service import CallDelivery, TutorCallService
from src.composition.coaching_setup import learning_feed
from src.services.voice_call_setup_service import VoiceCallSetupService
from src.services.workspace_service import WorkspaceService
from tests.support.recording_task_queue import make_task_queue
from tests.support.voice_tickets import DIGEST_KEY, call_kind_key, ticket_key
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore
from tests.unit.web.test_voice_web_call_app import MemoryStore

NOW = datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]


def _file(ledger, **args):
    out = write_learner_record(TEMPLATE, ledger, "", "", args, today=date(2026, 3, 2))
    assert out.written
    return out.text.encode()


class Files:
    def __init__(self, files: Dict[str, bytes]):
        self.files = files

    async def read(self, user_id, path, generation=None, max_bytes=None):
        if path not in self.files:
            raise FileNotFoundError(path)
        return SimpleNamespace(data=self.files[path])


class Projects:
    def __init__(self, archived=None):
        self.project = SimpleNamespace(user_id="u1", slug="vokabeln", template="learning", archived=archived,
                                       modes=[SimpleNamespace(mode="learning-practice")])

    async def get_project(self, user_id, slug):
        return self.project if slug == "vokabeln" else None


class Users:
    async def get_user(self, user_id):
        return SimpleNamespace(config=SimpleNamespace(timezone="UTC"))


def _service(bound="vokabeln", archived=None, files=None):
    async def template_of(user_id, slug):
        return TEMPLATE
    files = files if files is not None else {"projects/vokabeln/words.md": _file(WORDS, op="add", word="das Haus", use="say")}
    delivery = CallDelivery(notifications=None, files=None, queue=None, review_deadline_s=0)  # type: ignore[arg-type]  # unused by call_context
    projects = Projects(archived)
    service = TutorCallService(projects, template_of, Files(files), Users(), delivery=delivery, now=lambda: NOW)
    # The host's read of the voice binding (`VoiceBoundProject`, P8): the open project `bound` names, or None.
    service.host_bound = None if bound is None or archived is not None else projects.project
    return service


# The open project the voice binding names, as the host hands it to hook 6 (P8)
OPEN = Projects().project


def _files_with_meaning():
    return {"projects/vokabeln/words.md": _file(WORDS, op="add", word="das Haus", meaning="the house", use="say")}


async def test_a_bound_open_project_gives_its_block():
    service = _service(files=_files_with_meaning())

    context = await service.call_context(OPEN)

    assert context is not None and context.slug == "vokabeln"
    # the learner fields are empty: the profile went with the old ledgers (COACHING_PLATFORM_RFC §6.3 P5b2) until P16
    assert 'language: ""' in context.block
    assert '{id: "W1", word: "das Haus", meaning: "the house"}' in context.block


async def test_the_block_carries_an_empty_how_to_talk_and_the_words_already_answered_today():
    words = _file(WORDS, op="add", word="das Haus", meaning="the house", use="say")
    words = write_learner_record(TEMPLATE, WORDS, words.decode(), "", {"op": "update", "id": "W1", "result": "pass"},
                                 today=date(2026, 3, 2)).text.encode()
    service = _service(files={"projects/vokabeln/words.md": words})

    context = await service.call_context(OPEN)

    assert context is not None and context.words == ()
    assert 'how_to_talk: ""' in context.block
    assert '{word: "das Haus", meaning: "the house"}' in context.block


async def test_a_failing_read_gives_no_context_rather_than_failing_the_call():
    service = _service(files={})
    service._workspace = SimpleNamespace(read=_raise)
    assert await service.call_context(OPEN) is None


async def _raise(*args, **kwargs):
    raise RuntimeError("store down")


class _Agent:
    async def session_config(self, user_id, account_id, mode=VoiceMode.LELIK, *, lesson=False):
        return {"instructions": "base", "tools": []}


def _setup(tutor):
    store = MemoryStore()

    async def provider(user_id):
        return _Agent()
    async def bound_project(user_id):
        return tutor.host_bound
    return VoiceCallSetupService(store, SimpleNamespace(post=_raise), provider, digest_key=DIGEST_KEY,
                                 feed=learning_feed(tutor),  # hook 6's Learning part, as composition wires it
                                 bound_project=bound_project), store


async def test_a_bound_tutor_call_carries_the_block_and_names_the_project_on_its_record():
    service = _service(files=_files_with_meaning())
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    assert store.data[ticket_key("t1")]["instructions"].startswith("base\n\n")
    assert '{id: "W1", word: "das Haus", meaning: "the house"}' in store.data[ticket_key("t1")]["instructions"]
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor",
                                               "tutor_opening": {"slug": "vokabeln",
                                                                 "words": [{"id": "W1", "word": "das Haus"}]}}


async def test_a_bound_tutor_calls_opening_rides_its_call_kind_record():
    setup, store = _setup(_service(files=_files_with_meaning()))

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    record = store.data[call_kind_key("t1")]
    assert LessonOpening.from_record(record[OPENING_FIELD]) == LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),))
    assert not any(key.startswith("voice_tutor_lesson") for key in store.data)    # no per-user copy any more


async def test_an_unbound_tutor_call_and_other_modes_are_unchanged():
    service = _service(bound=None)
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    await setup.prepare("t2", "u1", "a1", "web", VoiceMode.INTERPRETER)

    assert store.data[ticket_key("t1")]["instructions"] == "base"
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor"}
    assert store.data[ticket_key("t2")]["instructions"] == "base"


class _LessonAgent:
    """Records the mode and the lesson flag each session config was asked for."""

    def __init__(self):
        self.asked: list = []

    async def session_config(self, user_id, account_id, mode=VoiceMode.LELIK, *, lesson=False):
        self.asked.append((mode, lesson))
        return {"instructions": "base", "tools": []}


def _lesson_setup(store, tutor, agent):
    async def provider(user_id):
        return agent
    async def bound_project(user_id):
        return tutor.host_bound
    return VoiceCallSetupService(store, SimpleNamespace(post=_raise), provider, digest_key=DIGEST_KEY,
                                 feed=learning_feed(tutor),   # hook 6's Learning part, as composition wires it
                                 bound_project=bound_project)


@pytest.mark.parametrize("bound,lesson", [("vokabeln", True), (None, False)], ids=["bound", "unbound"])
async def test_a_bound_tutor_call_is_a_lesson_and_an_unbound_one_is_not(bound, lesson):
    agent = _LessonAgent()

    await _lesson_setup(MemoryStore(), _service(bound=bound), agent).prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    assert agent.asked == [(VoiceMode.TUTOR, lesson)]


# -- the lesson's lists and the learnt list at call start --------------------------------------------------------

BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]


def _lesson_files():
    """topics.md with a Dentist block; words.md: two phrases of a lesson in that block, added and recalled on the call's
    day, one failed."""
    day = date(2026, 3, 2)
    topics = write_learner_record(TEMPLATE, BLOCKS, "", "", {"op": "add", "topic": "Dentist", "name": "Booking a check-up"},
                                  today=day).text
    words = ""
    for word, meaning, result in (("der Termin", "the appointment", "pass"), ("die Praxis", "the practice", "fail")):
        words = write_learner_record(TEMPLATE, WORDS, words, "", {"op": "add", "word": word, "meaning": meaning,
                                                                  "use": "say", "block": "B1"},
                                     today=day, blocks_text=topics).text
        record_id = f"W{words.count(chr(10))}"
        words = write_learner_record(TEMPLATE, WORDS, words, "", {"op": "update", "id": record_id, "result": result},
                                     today=day).text
    return {"projects/vokabeln/words.md": words.encode(), "projects/vokabeln/topics.md": topics.encode()}


async def test_the_block_carries_the_latest_lessons_phrases_once_and_the_open_topics():
    context = await _service(files=_lesson_files()).call_context(OPEN)

    assert context is not None and context.words == ()
    new_part = context.block.split("    new_phrases: [", 1)[1].split("    ]", 1)[0]
    practise_part = context.block.split("    practise_today: [", 1)[1].split("    ]", 1)[0]
    assert '{word: "der Termin", meaning: "the appointment"}' in new_part
    assert '{word: "die Praxis", meaning: "the practice"}' in new_part
    assert practise_part.strip() == ""                                   # in new_phrases, so not here too
    assert '    topics: [\n        "Dentist"\n    ]' in context.block


async def test_the_context_carries_the_learnt_list_weakest_first():
    context = await _service(files=_lesson_files()).call_context(OPEN)

    assert context is not None and context.learnt is not None
    assert context.learnt.day == date(2026, 3, 2)
    assert [(p.word, p.topic, p.last_fail) for p in context.learnt.phrases] == [("die Praxis", "Dentist", True),
                                                                                 ("der Termin", "Dentist", False)]


async def test_a_bound_call_declares_learnt_phrases_and_carries_its_list_together():
    setup, store = _setup(_service(files=_lesson_files()))

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    ticket = store.data[ticket_key("t1")]
    (local,) = ticket[CALL_LOCAL_TOOLS_FIELD]                          # the tool and its list ride one entry (§6.6, P8)
    tool = tool_from_config(local)
    assert tool is not None and tool.name == LEARNT_PHRASES
    assert [item.key for item in tool.items] == ["die Praxis", "der Termin"]
    assert ticket["tools"] == [] and LEARNT_FIELD not in ticket       # the older keys are no longer written


async def test_an_unbound_tutor_calls_ticket_is_exactly_what_it_was_before_the_lesson_lists():
    setup, store = _setup(_service(bound=None))

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    # Byte for byte the session the agent built plus the call's identity: no block, no tool, no learnt list.
    assert store.data[ticket_key("t1")] == {"instructions": "base", "tools": [], "user_id": "u1", "account_id": "a1",
                                            "call_kind": "web", "mode": "tutor"}
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor"}


# -- the call sent to its project ----------------------------------------------------------------------------------

CHANNEL = "C0LESSON"
REVIEW_DEADLINE_S = 1200
NAME = "call-2026-03-02-100000.md"
KEPT = f"projects/vokabeln/calls/{NAME}"
CALL_TEXT = ("# Lesson call\n\n2026-03-02 10:00–10:10\n\n---\n\n> Hallo\n\nHallo! Wie geht es dir?\n\n"
             "*Lelik's note:* The learner greeted without help.\n")


class BoundProjects(Projects):
    """The project with its Slack channel (a Learning project's workroom)."""

    def __init__(self, archived=None, channel: Optional[str] = CHANNEL):
        super().__init__(archived)
        self.project.bound_channel = channel


class Notifications:
    """The notification service's two calls, recorded: the Slack upload (answers `posted`) and a project run (answers
    `result`; the sending starts none, the review task one)."""

    def __init__(self, posted=True, result: Optional[NotifyResult] = None):
        self.posted = posted
        self.result = result or NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, turn_started=True)
        self.files: list = []
        self.runs: list = []

    async def notify_file_bytes(self, user_id, account_id, file_bytes, filename, title, channel_id_override=None,
                                platform_override=None):
        self.files.append(dict(user_id=user_id, data=file_bytes, filename=filename, title=title,
                               channel=channel_id_override, platform=platform_override))
        return self.posted

    async def notify(self, user_id, account_id, system_alert, *, kind, **kwargs):
        self.runs.append(dict(user_id=user_id, account_id=account_id, system_alert=system_alert, kind=kind, **kwargs))
        return self.result


class Alerts:
    def __init__(self):
        self.posts: list = []

    async def post(self, text):
        self.posts.append(text)


def sending_world(bound="vokabeln", archived=None, channel: Optional[str] = CHANNEL, **notifications):
    """A `TutorCallService` able to send a call: the bound project, the real workspace service over the in-memory store,
    recorded notifications and alerts. `bound` is the binding now (the send never reads it)."""
    async def template_of(user_id, slug):
        return TEMPLATE

    store, notes, alerts = InMemoryWorkspaceStore(), Notifications(**notifications), Alerts()
    queue, tasks = make_task_queue()
    delivery = CallDelivery(notifications=notes, files=WorkspaceService(store), queue=queue,  # type: ignore[arg-type]
                            review_deadline_s=REVIEW_DEADLINE_S, alerts=alerts)
    service = TutorCallService(BoundProjects(archived, channel), template_of, store, Users(),
                               delivery=delivery, now=lambda: NOW)
    return SimpleNamespace(service=service, notes=notes, store=store, alerts=alerts, tasks=tasks)


async def test_a_failed_upload_is_failed_and_neither_kept_nor_reviewed():
    # reviewer edit, lesson calls in the owner inbox: a call is sent only to the project it opened with
    # (`opening.slug`), so the send names one; what this test is about is unchanged
    w = sending_world(posted=False)

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=OPENING)

    assert (out.saved, out.reason) == (False, "failed")
    assert w.notes.runs == [] and w.store.live_text("u1", KEPT) is None


def _review_tasks(w):
    """(task name's last segment, dispatch deadline in seconds, decoded body) of every queued call review."""
    return [(r["task"]["name"].rsplit("/", 1)[-1], r["task"]["dispatch_deadline"].seconds,
             json.loads(r["task"]["http_request"]["body"]))
            for r in w.tasks.create_task_requests if b'"tutor_call_review"' in r["task"]["http_request"]["body"]]


async def test_a_sent_call_is_posted_in_the_projects_channel_kept_and_its_review_queued_not_run():
    # reviewer edit, lesson calls in the owner inbox: a call is sent only to the project it opened with
    # (`opening.slug`), so the send names one, and the file is the call with that opening's list (KEPT_TEXT)
    w = sending_world()

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=OPENING)

    assert (out.saved, out.reason) == (True, "")
    (posted,) = w.notes.files
    assert (posted["channel"], posted["platform"], posted["filename"]) == (CHANNEL, "slack", NAME)
    assert posted["data"] == KEPT_TEXT.encode("utf-8") and posted["title"] == "Lesson call"
    assert w.store.live_text("u1", KEPT) == KEPT_TEXT
    (task,) = _review_tasks(w)
    assert task == (f"tutor_call_review-{hashlib.sha256(f'u1:{KEPT}'.encode()).hexdigest()[:32]}", REVIEW_DEADLINE_S,
                    {"task_type": "tutor_call_review", "user_id": "u1", "slug": "vokabeln", "path": KEPT})
    assert w.notes.runs == [] and w.alerts.posts == []           # the run is the worker's, never the route's


async def test_a_second_press_of_the_same_call_keeps_one_file_and_queues_one_review():
    # reviewer edit, lesson calls in the owner inbox: a call is sent only to the project it opened with
    # (`opening.slug`), so the send names one; what this test is about is unchanged
    w = sending_world()

    first = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=OPENING)
    second = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=OPENING)

    assert first.saved and second.saved
    assert len(w.store.versions_of("u1", KEPT)) == 1
    assert len(_review_tasks(w)) == 1 and w.alerts.posts == []


async def test_a_review_not_queued_after_the_post_still_answers_saved_and_alerts():
    # reviewer edit, lesson calls in the owner inbox: a call is sent only to the project it opened with
    # (`opening.slug`), so the send names one, and the kept file is the call with that opening's list (KEPT_TEXT)
    w = sending_world()

    def refuse(request, **kwargs):
        raise RuntimeError("queue down")
    w.tasks.create_task = refuse

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=OPENING)

    assert out.saved and w.store.live_text("u1", KEPT) == KEPT_TEXT
    (alert,) = w.alerts.posts
    assert "vokabeln" in alert and "not queued" in alert


async def test_a_file_not_kept_after_the_post_alerts_and_queues_no_review():
    # reviewer edit, lesson calls in the owner inbox: a call is sent only to the project it opened with
    # (`opening.slug`), so the send names one; what this test is about is unchanged
    w = sending_world()
    w.store.fail_next["put"] = [RuntimeError("bucket down")]

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=OPENING)

    assert out.saved
    (alert,) = w.alerts.posts
    assert "not kept" in alert and "no review" in alert
    assert _review_tasks(w) == []


async def test_a_name_another_writer_holds_alerts_and_queues_no_review():
    # reviewer edit, lesson calls in the owner inbox: a call is sent only to the project it opened with
    # (`opening.slug`), so the send names one; what this test is about is unchanged
    w = sending_world()
    w.store.seed("u1", KEPT, "another file", origin="chat")

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=OPENING)

    assert out.saved and w.store.live_text("u1", KEPT) == "another file"
    (alert,) = w.alerts.posts
    assert "holds another file" in alert
    assert _review_tasks(w) == []


def _list_part(text):
    """The non-empty lines after the must-say heading."""
    return [line for line in text.split(MUST_SAY_HEADING, 1)[1].splitlines() if line]


async def test_a_sent_call_carries_the_list_it_opened_with_in_the_posted_and_the_kept_file():
    w = sending_world()
    opening = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"), MustSayWord("W2", 'die  "Katze"')))

    await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=opening)

    kept = w.store.live_text("u1", KEPT)
    assert kept == with_must_say(CALL_TEXT, opening.words) and kept.startswith(CALL_TEXT.rstrip("\n"))
    assert _list_part(kept) == ['- W1: "das Haus"', '- W2: "die \\"Katze\\""']   # one JSON string per word
    assert w.notes.files[0]["data"].decode("utf-8") == kept


async def test_an_opening_with_nothing_due_says_so():
    w = sending_world()

    await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=LessonOpening("vokabeln", ()))

    assert _list_part(w.store.live_text("u1", KEPT)) == ["(none)"]


async def test_a_word_due_today_after_a_fail_is_on_must_say_and_never_in_the_learnt_list():
    # Failed yesterday, so it is due today (a recheck) and would be the weakest learnt phrase: the call is judged on it.
    day = date(2026, 3, 1)
    words = write_learner_record(TEMPLATE, WORDS, "", "", {"op": "add", "word": "der Termin", "use": "say"},
                                 today=day).text
    words = write_learner_record(TEMPLATE, WORDS, words, "", {"op": "update", "id": "W1", "result": "fail"},
                                 today=day).text
    files = {"projects/vokabeln/words.md": words.encode()}

    context = await _service(files=files).call_context(OPEN)

    assert context is not None and [w.record_id for w in context.words] == ["W1"]
    assert context.learnt is not None and context.learnt.phrases == ()


# ---------------------------------------------------------------------------------------------- sent from the owner inbox
# decisions/lesson_calls_in_owner_inbox.md: a lesson call kept in the owner inbox is sent, on the owner's press, to the
# project it opened with (never the binding of the moment), kept first; a call already kept there was sent, so nothing is
# posted or reviewed again; a file kept for a post that failed is taken back, so the next press sends it.

OPENING = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),))
KEPT_TEXT = with_must_say(CALL_TEXT, OPENING.words)


async def _send(w, opening=OPENING):
    return await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=opening)


@pytest.mark.parametrize("bound", [None, "another-project"], ids=["unbound-now", "rebound"])
async def test_a_call_goes_to_the_project_it_opened_with_whatever_the_binding_is_now(bound):
    w = sending_world(bound=bound)

    out = await _send(w)

    assert (out.saved, out.reason) == (True, "")
    (posted,) = w.notes.files
    assert posted["channel"] == CHANNEL and posted["data"].decode("utf-8") == KEPT_TEXT
    assert w.store.live_text("u1", KEPT) == KEPT_TEXT and len(_review_tasks(w)) == 1


@pytest.mark.parametrize("world, opening", [
    (dict(), None),                                                                   # the call names no project
    (dict(archived=SimpleNamespace(outcome="stopped")), OPENING),                    # its project was closed since
    (dict(), LessonOpening("gone", ())),                                              # its project is not there
    (dict(channel=None), OPENING),                                                    # its project has no channel
], ids=["no-opening", "closed", "missing", "no-channel"])
async def test_a_call_whose_project_is_not_open_with_a_channel_is_no_project_and_nothing_is_kept_or_sent(world,
                                                                                                        opening):
    w = sending_world(**world)

    out = await _send(w, opening)

    assert (out.saved, out.reason) == (False, "no_project")
    assert w.notes.files == [] and w.store.live_text("u1", KEPT) is None and _review_tasks(w) == []
    assert w.notes.runs == []


async def test_an_unreadable_project_is_failed_and_nothing_is_kept_or_sent():
    w = sending_world()

    async def down(user_id, slug):
        raise RuntimeError("store down")
    w.service._projects.get_project = down

    out = await _send(w)

    assert (out.saved, out.reason) == (False, "failed")
    assert w.notes.files == [] and w.store.live_text("u1", KEPT) is None


async def test_a_call_already_kept_in_its_project_was_sent_and_a_second_send_posts_and_reviews_nothing():
    w = sending_world()

    first, second = await _send(w), await _send(w)

    assert first.saved and second.saved
    assert len(w.notes.files) == 1 and len(_review_tasks(w)) == 1 and w.alerts.posts == []
    assert len(w.store.versions_of("u1", KEPT)) == 1


@pytest.mark.parametrize("post", ["refused", "raised"])
async def test_a_post_that_failed_takes_the_kept_file_back_so_the_next_send_posts_it(post):
    w = sending_world(posted=False)
    if post == "raised":
        async def boom(*args, **kwargs):
            raise RuntimeError("slack down")
        w.notes.notify_file_bytes = boom

    out = await _send(w)

    assert (out.saved, out.reason) == (False, "failed")
    assert w.store.live_text("u1", KEPT) is None and _review_tasks(w) == [] and w.alerts.posts == []
    w.notes.posted = True
    if post == "raised":
        del w.notes.notify_file_bytes
    again = await _send(w)
    assert again.saved and w.store.live_text("u1", KEPT) == KEPT_TEXT
    assert len(w.notes.files) == (2 if post == "refused" else 1) and len(_review_tasks(w)) == 1


async def test_a_kept_file_that_cannot_be_taken_back_after_a_failed_post_is_alerted():
    w = sending_world(posted=False)
    w.store.fail_next["delete"] = [RuntimeError("bucket down")]

    out = await _send(w)

    assert (out.saved, out.reason) == (False, "failed")
    (alert,) = w.alerts.posts
    assert "vokabeln" in alert and "could not be taken back" in alert


# -- the neutral shapes (COACHING_PLATFORM_RFC §6.2 row 21, §6.6) ---------------------------------------------------------

from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD, tool_from_config  # noqa: E402
from src.domain.coaching_types.learning.voice_learnt_phrases import learnt_phrases_tool  # noqa: E402


async def test_an_opening_of_another_type_is_no_project_and_nothing_is_kept_or_sent():
    # The host carries the opening as a `CallOpening`; Learning's source sends only its own lesson opening.
    w = sending_world()

    out = await _send(w, SimpleNamespace(slug="vokabeln", words=(), to_record=lambda: {"slug": "vokabeln"}))

    assert (out.saved, out.reason) == (False, "no_project")
    assert w.notes.files == [] and w.store.live_text("u1", KEPT) is None and _review_tasks(w) == []


async def test_a_bound_call_carries_its_list_in_the_call_local_shape_alone():
    # P8 (§6.6): the relay reads `call_local_tools` alone, so the older keys (`tutor_learnt`, the `learnt_phrases`
    # declaration under `tools`) are no longer written; the call-local tool carries the call context's list exactly.
    service = _service(files=_lesson_files())
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    ticket = store.data[ticket_key("t1")]
    context = await service.call_context(OPEN)
    assert context is not None and context.learnt is not None
    (local,) = ticket[CALL_LOCAL_TOOLS_FIELD]
    assert local == learnt_phrases_tool(context.learnt).to_config()
    assert tool_from_config(local) == learnt_phrases_tool(context.learnt)
    assert LEARNT_FIELD not in ticket and ticket["tools"] == []


async def test_an_unbound_tutor_call_carries_no_call_local_tools():
    setup, store = _setup(_service(bound=None))

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    assert CALL_LOCAL_TOOLS_FIELD not in store.data[ticket_key("t1")]


# -- hook 6's Learning part (P8): the call config carries the call-local tool alone ----------------------------------

async def test_learnings_feed_answers_only_a_tutor_call_and_never_reads_for_another():
    reads = []

    class _Counting:
        async def call_context(self, project):
            reads.append(project.user_id)
            return None
    feed = learning_feed(_Counting())
    assert await feed(OPEN, VoiceMode.LELIK.value) is None and await feed(OPEN, VoiceMode.INTERPRETER.value) is None
    assert reads == []
    assert await feed(OPEN, VoiceMode.TUTOR.value) is None and reads == ["u1"]
    from src.domain.coaching_hooks import no_feed
    assert learning_feed(None) is no_feed


# -- the call of a course (COACHING_PLATFORM_RFC §5.6.2) -------------------------------------------------------------

TASK = CallTask("Toy task one", SittingLine("plan-1", 1, "u1", 1, "u1:l1"))
COURSE = CallCourse(language="Toylang", first_language="Otherlang", how_to_talk="Toy wish", task=TASK,
                    next_up=NextUp(phrases=("toy next",)))


def _course_service(course, asked=None):
    async def of(user_id, slug, zone):
        if asked is not None:
            asked.append((user_id, slug, zone))
        if isinstance(course, Exception):
            raise course
        return course

    service = _service(files=_lesson_files())
    service._course = of
    return service


async def test_a_courses_call_has_its_languages_its_task_and_the_three_lists():
    asked = []
    context = await _course_service(COURSE, asked).call_context(OPEN)

    assert asked == [("u1", "vokabeln", "UTC")] and context is not None
    assert context.task == TASK and context.opening == LessonOpening("vokabeln", (), TASK, VoicePace.VERY_SLOW)
    for line in ('language: "Toylang"', 'first_language: "Otherlang"', 'how_to_talk: "Toy wish"', 'task: "Toy task one"'):
        assert f"    {line}\n" in context.block
    assert context.learnt is None
    assert [t.name for t in context.course_tools] == [LEARNT_PHRASES, "phrases_under_review", "next_phrases"]


async def test_a_courses_call_that_cannot_read_the_course_runs_without_its_task_and_says_so_when_asked():
    context = await _course_service(RuntimeError("down")).call_context(OPEN)

    assert context is not None and context.task is None and '    task: ""\n' in context.block
    assert context.course_tools[-1].texts["none"] == NEXT_UNREAD


async def test_a_project_that_is_no_course_gets_the_call_it_always_got():
    plain, asked = await _service(files=_lesson_files()).call_context(OPEN), await _course_service(None).call_context(OPEN)

    assert asked == plain and asked is not None and asked.learnt is not None
    assert asked.course_tools == () and "task" not in asked.opening.to_record()


async def test_a_courses_ticket_carries_the_three_tools_and_its_record_the_task():
    setup, store = _setup(_course_service(COURSE))

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    tools = [tool_from_config(t) for t in store.data[ticket_key("t1")][CALL_LOCAL_TOOLS_FIELD]]
    assert [t.name for t in tools] == [LEARNT_PHRASES, "phrases_under_review", "next_phrases"]
    assert LessonOpening.from_record(store.data[call_kind_key("t1")][OPENING_FIELD]).task == TASK


async def test_a_sent_call_is_kept_with_the_task_it_was_given():
    w = sending_world()

    await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=LessonOpening("vokabeln", (), TASK))

    kept = w.store.live_text("u1", KEPT)
    assert task_of(kept) == TASK and kept.startswith(CALL_TEXT.rstrip("\n"))
