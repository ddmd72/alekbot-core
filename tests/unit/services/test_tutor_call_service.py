"""`TutorCallService`: a tutor call's block from the bound Learning project, and the call sent to that project (posted in
its channel, kept in its workspace, the call review run started). Fakes with semantics for the workspace (the real
`WorkspaceService` over the in-memory store) and the project store; the Slack upload and the run are recorded at the
notification service's boundary, their answers scripted."""
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Dict, Optional

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.agent import AgentStatus
from src.domain.learner_record_write import write_learner_record
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import NotifyResult
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.voice_mode import VoiceMode
from src.services.tutor_call_service import CallDelivery, TutorCallService
from src.services.voice_call_setup_service import VoiceCallSetupService
from src.services.workspace_service import WorkspaceService
from tests.support.recording_task_queue import make_task_queue
from tests.support.voice_tickets import DIGEST_KEY, call_kind_key, ticket_key
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore
from tests.unit.web.test_voice_web_call_app import MemoryStore

NOW = datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS, PROFILE = (TEMPLATE.ledgers_with_role(role)[0] for role in (RegistryRole.WORDS, RegistryRole.PROFILE))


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
        self.project = SimpleNamespace(slug="vokabeln", archived=archived, modes=[SimpleNamespace(mode="learning-practice")])

    async def get_project(self, user_id, slug):
        return self.project if slug == "vokabeln" else None


class Users:
    async def get_user(self, user_id):
        return SimpleNamespace(config=SimpleNamespace(timezone="UTC"))


def _service(bound="vokabeln", archived=None, files=None):
    async def bound_project(user_id):
        return bound

    async def template_of(user_id, slug):
        return TEMPLATE
    files = files if files is not None else {"projects/vokabeln/words.md": _file(WORDS, op="add", word="das Haus", use="say"),
                                             "projects/vokabeln/profile.md": _file(PROFILE, op="add", language="German")}
    delivery = CallDelivery(notifications=None, files=None, queue=None, review_deadline_s=0)  # type: ignore[arg-type]  # unused by call_context
    return TutorCallService(bound_project, Projects(archived), template_of, Files(files), Users(), delivery=delivery,
                            now=lambda: NOW)


async def test_an_unbound_user_has_no_context():
    service = _service(bound=None)
    assert await service.call_context("u1") is None


async def test_a_closed_bound_project_has_no_context():
    service = _service(archived=SimpleNamespace(outcome="stopped"))
    assert await service.call_context("u1") is None


async def test_a_bound_open_project_gives_its_block():
    service = _service()

    context = await service.call_context("u1")

    assert context is not None and context.slug == "vokabeln"
    assert 'language: "German"' in context.block and '{id: "W1", word: "das Haus"}' in context.block


async def test_a_failing_read_gives_no_context_rather_than_failing_the_call():
    service = _service(files={})
    service._workspace = SimpleNamespace(read=_raise)
    assert await service.call_context("u1") is None


async def _raise(*args, **kwargs):
    raise RuntimeError("store down")


class _Agent:
    async def session_config(self, user_id, account_id, mode=VoiceMode.LELIK):
        return {"instructions": "base", "tools": []}


def _setup(tutor):
    store = MemoryStore()

    async def provider(user_id):
        return _Agent()
    return VoiceCallSetupService(store, SimpleNamespace(post=_raise), provider, digest_key=DIGEST_KEY,
                                 tutor_calls=tutor), store


async def test_a_bound_tutor_call_carries_the_block_and_names_the_project_on_its_record():
    service = _service()
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    assert store.data[ticket_key("t1")]["instructions"].startswith("base\n\n")
    assert '{id: "W1", word: "das Haus"}' in store.data[ticket_key("t1")]["instructions"]
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor", "tutor_project": "vokabeln"}


async def test_an_unbound_tutor_call_and_other_modes_are_unchanged():
    service = _service(bound=None)
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    await setup.prepare("t2", "u1", "a1", "web", VoiceMode.INTERPRETER)

    assert store.data[ticket_key("t1")]["instructions"] == "base"
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor"}
    assert store.data[ticket_key("t2")]["instructions"] == "base"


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
    """The notification service's two calls the sending makes, recorded: the Slack upload (answers `posted`) and the
    project's run (answers a delivered or undelivered result, or raises `run_error`)."""

    def __init__(self, posted=True, delivered=True, run_error: Optional[Exception] = None):
        self.posted, self.delivered, self.run_error = posted, delivered, run_error
        self.files: list = []
        self.runs: list = []

    async def notify_file_bytes(self, user_id, account_id, file_bytes, filename, title, channel_id_override=None,
                                platform_override=None):
        self.files.append(dict(user_id=user_id, data=file_bytes, filename=filename, title=title,
                               channel=channel_id_override, platform=platform_override))
        return self.posted

    async def notify(self, user_id, account_id, system_alert, *, kind, **kwargs):
        if self.run_error is not None:
            raise self.run_error
        self.runs.append(dict(user_id=user_id, account_id=account_id, system_alert=system_alert, kind=kind, **kwargs))
        return NotifyResult(delivered=self.delivered, agent_status=AgentStatus.SUCCESS,
                            error=None if self.delivered else "agent_failed", turn_started=True)


class Alerts:
    def __init__(self):
        self.posts: list = []

    async def post(self, text):
        self.posts.append(text)


def sending_world(bound="vokabeln", archived=None, channel: Optional[str] = CHANNEL, **notifications):
    """A `TutorCallService` able to send a call: the bound project, the real workspace service over the in-memory store,
    recorded notifications and alerts."""
    async def bound_project(user_id):
        if isinstance(bound, Exception):
            raise bound
        return bound

    async def template_of(user_id, slug):
        return TEMPLATE

    store, notes, alerts = InMemoryWorkspaceStore(), Notifications(**notifications), Alerts()
    queue, tasks = make_task_queue()
    delivery = CallDelivery(notifications=notes, files=WorkspaceService(store), queue=queue,  # type: ignore[arg-type]
                            review_deadline_s=REVIEW_DEADLINE_S, alerts=alerts)
    service = TutorCallService(bound_project, BoundProjects(archived, channel), template_of, store, Users(),
                               delivery=delivery, now=lambda: NOW)
    return SimpleNamespace(service=service, notes=notes, store=store, alerts=alerts, tasks=tasks)


async def test_a_sent_call_is_posted_in_the_projects_channel_kept_and_its_review_run_starts_with_the_whole_text():
    w = sending_world()

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call")

    assert (out.saved, out.reason) == (True, "")
    (posted,) = w.notes.files
    assert (posted["channel"], posted["platform"], posted["filename"]) == (CHANNEL, "slack", NAME)
    assert posted["data"] == CALL_TEXT.encode("utf-8") and posted["title"] == "Lesson call"
    assert w.store.live_text("u1", KEPT) == CALL_TEXT
    (run,) = w.notes.runs
    assert run["project_slug"] == "vokabeln" and run["origin_detail"] == "tutor_call"
    assert run["agent_id_override"] == "smart_response_agent_u1" and run["account_id"] == "a1"
    # A reminder may end silent; this run answers the learner who asked for it.
    assert run["kind"] is NotificationKind.EXTERNAL_TASK
    event = run["turn_event"]
    assert event.lines == tuple(CALL_TEXT.splitlines())          # the run needs no read round
    assert "lang-call-review" in event.header and f"workspace:{KEPT}" in event.header
    assert f"workspace:{KEPT}" in run["system_alert"]           # the stored frame names the file for later turns
    assert w.ensured == ["u1"] and w.alerts.posts == []


@pytest.mark.parametrize("world", [
    dict(bound=None),                                            # no binding
    dict(archived=SimpleNamespace(outcome="stopped")),           # the bound project was closed
    dict(bound="gone"),                                          # the pointer names no project
    dict(channel=None),                                          # a project with no channel to post in
], ids=["unbound", "closed", "missing", "no-channel"])
async def test_no_open_bound_project_with_a_channel_is_no_project_and_nothing_is_sent(world):
    w = sending_world(**world)

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call")

    assert (out.saved, out.reason) == (False, "no_project")
    assert w.notes.files == [] and w.notes.runs == [] and w.store.live_text("u1", KEPT) is None


async def test_an_unreadable_binding_is_failed_and_nothing_is_sent():
    w = sending_world(bound=RuntimeError("store down"))

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call")

    assert (out.saved, out.reason) == (False, "failed")
    assert w.notes.files == [] and w.notes.runs == []


async def test_a_failed_upload_is_failed_and_neither_kept_nor_reviewed():
    w = sending_world(posted=False)

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call")

    assert (out.saved, out.reason) == (False, "failed")
    assert w.notes.runs == [] and w.store.live_text("u1", KEPT) is None


@pytest.mark.parametrize("notifications", [dict(delivered=False), dict(run_error=RuntimeError("model down"))],
                         ids=["not-delivered", "raised"])
async def test_a_review_run_that_fails_after_the_post_still_answers_saved_and_alerts(notifications):
    w = sending_world(**notifications)

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call")

    assert out.saved
    assert w.store.live_text("u1", KEPT) == CALL_TEXT
    (alert,) = w.alerts.posts
    assert "vokabeln" in alert and "review run" in alert


async def test_a_file_not_kept_after_the_post_alerts_and_the_run_still_starts_with_the_text():
    w = sending_world()
    w.store.fail_next["put"] = [RuntimeError("bucket down")]

    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call")

    assert out.saved
    (alert,) = w.alerts.posts
    assert "not kept" in alert
    (run,) = w.notes.runs
    assert run["turn_event"].lines == tuple(CALL_TEXT.splitlines()) and "workspace:" not in run["turn_event"].header
    assert "workspace:" not in run["system_alert"]
