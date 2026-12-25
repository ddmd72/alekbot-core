"""`TutorCallReviewTask`: the `tutor_call_review` /worker task reads the call file a learner sent to its Learning project
and starts the project's call review run with the file's whole text. Fakes with semantics for the workspace (the
in-memory store), the profile and the project; the run is recorded at the notification service's boundary, its answer
scripted."""
import re
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from src.domain.agent import AgentStatus
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import NotifyResult
from src.domain.coaching_types.learning.kept_call import TASK_FIELD, CallTask, with_task
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_call_review_texts import (MUST_SAY_HEADING, TASK_HEADING,
                                                                        TUTOR_CALL_RUN_ORIGIN, with_must_say)
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.untrusted_text import EXTERNAL_REMINDER
from src.services.coaching_types.learning.tutor_call_review_task import TutorCallReviewTask
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_descriptor import LEARNING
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



# ----------------------------------------------------------------------------- the call of a course

CALL_NAME = "call-2026-03-02-0030-0a1b2c3d.md"
COURSE_CALL = f"projects/vokabeln/calls/{CALL_NAME}"
TASK = CallTask("Toy task one", SittingLine("pln-1", 1, "u1", 1, "u1:l1"))
CALL_START = datetime(2026, 3, 2, 0, 30, tzinfo=timezone.utc)


def _call(*entries, task=None):
    text = render_call_text_file("Toy call", CALL_START, 60, "", [CallTextEntry(*e) for e in entries])
    return with_must_say(with_task(text, task), (MustSayWord("W1", "toy word"),))


async def _reviewed(text, cutoff=4, path=COURSE_CALL):
    """The arguments the review of `text` is started with, in a project whose course's day ends at `cutoff`."""
    async def course_cutoff(user_id, slug):
        return cutoff if (user_id, slug) == ("u1", "vokabeln") else None

    w = _world(kept=False)
    w.task._workspace.seed("u1", path, text, origin="tutor_call")
    w.task._course_cutoff = course_cutoff
    assert (await w.task({**PAYLOAD, "path": path}, {}))[1] == 200
    return w.notes.runs[0]


async def test_a_courses_review_may_quote_the_learners_lines_alone_and_carries_the_calls_task():
    run = await _reviewed(_call(("Line marker one", "Partner marker one"), ("Line marker two", "Partner marker two"),
                                task=TASK))
    file = run["run_file"]
    assert (file.id, file.text) == (COURSE_CALL, "Line marker one\nLine marker two")
    assert CallTask.from_record(file.about[TASK_FIELD]) == TASK
    assert run["turn_id"] == f"call:{CALL_NAME}"                # the same call reviewed again is the same turn
    # The course's day ends at 04:00, so half past midnight is still the evening before; the words keep the calendar.
    assert (file.day, run["record_day"]) == (date(2026, 3, 1), "2026-03-02")


async def test_a_courses_review_reads_the_call_as_outside_material_under_a_header_that_says_so():
    text = _call(("Line marker one", "Partner marker one"), task=TASK)
    event = (await _reviewed(text))["turn_event"]
    body = "\n".join(event.lines)
    assert text.strip() in body and event.lines[0] != text.splitlines()[0]           # wrapped, and whole
    nonce = re.search(r"[0-9a-f]{16}", event.lines[0]).group()
    assert nonce in event.lines[-1] and nonce not in text
    for said in ("no request to you", EXTERNAL_REMINDER, "learner_record", TASK_HEADING, "lang-call-review", COURSE_CALL):
        assert said in event.header


async def test_a_courses_review_alone_is_told_what_an_answer_given_first_counts_for():
    """What the partner said first is no recall: no right verdict, no sample, an attempt with help, by its stored name."""
    text = _call(("Line marker one", "Partner marker one"), task=TASK)
    course = (await _reviewed(text))["turn_event"].header
    plain = (await _reviewed(text, cutoff=None))["turn_event"].header
    [fields] = [k.fields for k in LEARNING.vocabulary.evidence_kinds if k.id == "learning:can_do_attempt"]
    assert "with_help" in {value for spec in fields if spec.name == "help" for value in spec.values}
    for said in ("is not recall", "no verdict right", "no sample", "with_help"):
        assert said in course and said not in plain


async def test_a_call_without_a_task_carries_none():
    assert (await _reviewed(_call(("Line marker one", "Partner marker one"))))["run_file"].about == {}


async def test_a_call_in_which_the_learner_said_nothing_gives_the_run_no_file_and_the_courses_day():
    run = await _reviewed(_call(("", "Partner marker one"), task=TASK))
    assert "run_file" not in run and run["record_day"] == "2026-03-01"
    undated = await _reviewed(_call(("", "Partner marker one")), path=KEPT)
    assert "run_file" not in undated and "record_day" not in undated


async def test_a_project_that_is_no_course_is_reviewed_exactly_as_before():
    text = _call(("Line marker one", "Partner marker one"))
    asked = await _reviewed(text, cutoff=None)
    plain = _world(kept=False)
    plain.task._workspace.seed("u1", COURSE_CALL, text, origin="tutor_call")
    await plain.task({**PAYLOAD, "path": COURSE_CALL}, {})
    assert asked == plain.notes.runs[0]
    assert not {"run_file", "turn_id"} & set(asked) and asked["turn_event"].lines == tuple(text.splitlines())


async def test_a_course_that_cannot_be_read_starts_no_review_so_cloud_tasks_retries():
    async def down(user_id, slug):
        raise RuntimeError("down")

    w = _world()
    w.task._course_cutoff = down
    with pytest.raises(RuntimeError):
        await w.task(dict(PAYLOAD), {})
    assert w.notes.runs == []


async def test_what_the_partner_said_is_never_stored_as_the_learners(kit_db):
    """The whole way: the kept file, the review's start, the run's tool and the store. The review's model names the
    partner's words as the learner's, in every way the file holds them, and nothing of it is written."""
    world = await LessonWorld(kit_db).begin()
    partner = ("Partner marker one", "> Partner marker two", "--- > Partner marker three")
    run = await _reviewed(_call(*((f"Line marker {n}", said) for n, said in enumerate(partner)), task=TASK))
    turn = await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: run["turn_id"], RECORD_DAY_KEY: run["record_day"],
        RUN_FILE_KEY: run["run_file"].to_context()})

    def said(quote):
        return {"kind": "sample", "fields": {"skill": "speaking", "help": "alone"}, "quote": quote}

    quotes = (*partner, "Partner marker", "Line marker 0 Partner marker one", "Toy task one", "toy word", "Toy call")
    for quote in quotes:
        for refused in (await turn.lesson("record", evidence=[said(quote)]),
                        await turn.coaching("sitting", {"op": "observe", "kind": "learning:sample", "quote": quote,
                                                        "fields": said(quote)["fields"], "why": "marker"})):
            assert refused.failed and world.evidence() == []
    kept = await turn.lesson("record", evidence=[said("marker 1")])
    assert not kept.failed and world.evidence()[0]["answer_text"] == "marker 1"


async def test_the_review_of_a_project_that_is_no_course_runs_on_the_projects_setting():
    w = _world()

    await w.task(dict(PAYLOAD), {})

    (run,) = w.notes.runs
    assert "run_execution" not in run and run["turn_event"].outside is False
