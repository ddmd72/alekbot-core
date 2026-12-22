"""`TutorCallReviewTask`: the `tutor_call_review` /worker task reads the call file a learner sent to its Learning project
and starts the project's call review run with the file's whole text. Fakes with semantics for the workspace (the
in-memory store), the profile and the project; the run is recorded at the notification service's boundary, its answer
scripted."""
from types import SimpleNamespace

import pytest

from src.domain.agent import AgentStatus
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import NotifyResult
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_call_review_texts import MUST_SAY_HEADING, with_must_say
from src.services.coaching_types.learning.tutor_call_review_task import TutorCallReviewTask
from tests.unit.coaching_types.learning.test_tutor_call_service import CALL_TEXT, KEPT, Notifications
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

PAYLOAD = {"user_id": "u1", "slug": "vokabeln", "path": KEPT}


class Users:
    def __init__(self, profile):
        self.profile = profile

    async def get_user(self, user_id):
        return self.profile if user_id == "u1" else None


class Projects:
    def __init__(self, archived=None):
        self.project = SimpleNamespace(slug="vokabeln", archived=archived)

    async def get_project(self, user_id, slug):
        return self.project if (user_id, slug) == ("u1", "vokabeln") else None


def _world(profile=SimpleNamespace(is_active=True, account_id="acc-9"), archived=None, kept=True, result=None):
    store = InMemoryWorkspaceStore()
    if kept:
        store.seed("u1", KEPT, CALL_TEXT, origin="tutor_call")
    notes, ensured = Notifications(result=result), []

    async def ensure_agents(user_id):
        ensured.append(user_id)
    task = TutorCallReviewTask(users=Users(profile), projects=Projects(archived), workspace=store,
                               notification_service=notes, ensure_agents=ensure_agents)  # type: ignore[arg-type]
    return SimpleNamespace(task=task, notes=notes, ensured=ensured)


async def test_the_review_run_gets_the_kept_files_whole_text_and_the_profiles_account():
    w = _world()

    body, status = await w.task(dict(PAYLOAD), {})

    assert (body, status) == ({"status": "reviewed"}, 200)
    (run,) = w.notes.runs
    assert run["account_id"] == "acc-9"                           # the stored profile's, read fresh
    assert run["project_slug"] == "vokabeln" and run["origin_detail"] == "tutor_call"
    assert run["agent_id_override"] == "smart_response_agent_u1" and run["suppress_transient_retry"] is True
    # A reminder may end silent; this run answers the learner who asked for it.
    assert run["kind"] is NotificationKind.EXTERNAL_TASK
    event = run["turn_event"]
    assert event.lines == tuple(CALL_TEXT.splitlines())          # the run needs no read round
    assert "lang-call-review" in event.header and f"workspace:{KEPT}" in event.header
    assert f"workspace:{KEPT}" in run["system_alert"]           # the stored frame names the file for later turns
    assert w.ensured == ["u1"]


@pytest.mark.parametrize("payload", [
    {"slug": "vokabeln", "path": KEPT},                                           # no user
    {"user_id": "u1", "path": KEPT},                                              # no project
    {"user_id": "u1", "slug": "vokabeln", "path": "projects/vokabeln/words.md"},  # not a call file
    {"user_id": "u1", "slug": "vokabeln", "path": "projects/other/calls/call-x.md"},  # another project's folder
    {"user_id": "u1", "slug": "vokabeln", "path": "projects/vokabeln/calls/sub/call-x.md"},  # below the folder
    {"user_id": "u1", "slug": "vokabeln", "path": "projects/vokabeln/calls/"},    # the folder itself
], ids=["no-user", "no-slug", "registry-file", "other-project", "nested", "folder"])
async def test_a_body_that_names_no_call_file_of_the_project_is_400_and_runs_nothing(payload):
    w = _world()

    _, status = await w.task(payload, {})

    assert status == 400 and w.notes.runs == []


@pytest.mark.parametrize("world", [
    dict(profile=None),                                                    # the profile is gone
    dict(profile=SimpleNamespace(is_active=False, account_id="acc-9")),    # locked since the press
    dict(profile=SimpleNamespace(is_active=True, account_id="")),          # no account to bill
    dict(archived=SimpleNamespace(outcome="stopped")),                     # the project closed since the press
], ids=["no-profile", "inactive", "no-account", "closed-project"])
async def test_nothing_runs_without_an_active_account_or_an_open_project(world):
    w = _world(**world)

    body, status = await w.task(dict(PAYLOAD), {})

    assert (body, status) == ({"status": "skipped"}, 200) and w.notes.runs == []


async def test_a_kept_file_that_is_gone_runs_nothing_and_is_not_retried():
    w = _world(kept=False)

    body, status = await w.task(dict(PAYLOAD), {})

    assert (body, status) == ({"status": "gone"}, 200) and w.notes.runs == []


async def test_a_turn_that_never_started_is_503_so_cloud_tasks_retries():
    w = _world(result=NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error="no channel"))

    _, status = await w.task(dict(PAYLOAD), {})

    assert status == 503


async def test_the_review_reads_the_list_the_kept_file_ends_with_and_the_header_says_how_to_read_it():
    listed = with_must_say(CALL_TEXT, (MustSayWord("W1", "das Haus"),))
    w = _world(kept=False)
    w.task._workspace.seed("u1", KEPT, listed, origin="tutor_call")

    await w.task(dict(PAYLOAD), {})

    event = w.notes.runs[0]["turn_event"]
    assert event.lines == tuple(listed.splitlines()) and event.lines[-1] == '- W1: "das Haus"'
    # The header names the part and its two other states: nothing due, and no list at all.
    assert MUST_SAY_HEADING in event.header and "(none)" in event.header
    assert "A file without that part" in event.header


async def test_a_started_turn_that_failed_is_final():
    w = _world(result=NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error="agent_failed",
                                   turn_started=True))

    body, status = await w.task(dict(PAYLOAD), {})

    assert (body, status) == ({"status": "reviewed"}, 200) and len(w.notes.runs) == 1


async def test_the_runs_records_are_dated_by_the_calls_day_the_kept_files_name_holds():
    dated = "projects/vokabeln/calls/call-2026-03-01-2350-0a1b2c3d.md"     # held late on the 1st, reviewed later
    w = _world(kept=False)
    w.task._workspace.seed("u1", dated, CALL_TEXT, origin="tutor_call")

    await w.task({"user_id": "u1", "slug": "vokabeln", "path": dated}, {})

    assert w.notes.runs[0]["record_day"] == "2026-03-01"


async def test_a_kept_file_whose_name_holds_no_day_leaves_the_runs_own_day():
    w = _world()

    await w.task(dict(PAYLOAD), {})

    assert "record_day" not in w.notes.runs[0]

