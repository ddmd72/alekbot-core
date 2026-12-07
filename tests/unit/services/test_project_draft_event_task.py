"""The `project_draft_event` worker task (`src/services/project_draft_event_task.py`): one background Smart turn per draft
and outcome, in the proposal's place, with the bare frame for history and the keyed header as a turn event; a turn that
never started is retried, a started one is final, a redelivery runs nothing; a done model switch posts its one-time
line first.

The marks and the project record live in the real stores on the evaluating fake; the notification service records the
runs and answers what the test scripts; the empty-answer reporter is the real one without a sink."""
import logging
from typing import Any, List, Optional

import pytest

from src.adapters.firestore_dedup_store import FirestoreDedupStore
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.agent import AgentStatus
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import EMPTY_ANSWER_ERROR, NotifyResult
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult, ProjectDraftEvent, draft_event
from src.domain.project_draft_event_texts import render_event_header
from src.domain.turn_event import TurnEvent
from src.domain.ui_messages import UIMessage
from src.domain.user import UserProfile
from src.services.background_empty_answer_reporter import BackgroundEmptyAnswerReporter
from src.services.project_draft_event_task import ProjectDraftEventTask
from src.services.project_session_service import ProjectSessionService
from tests.support.firestore_eval import EvalDb
from tests.support.project_draft_events import (
    ACCOUNT, CHEAP, MAIN, SLUG, USER, Notifications, delivered, draft, failed_after_start, not_started,
)


class Users:
    def __init__(self, profile: Optional[UserProfile]) -> None:
        self.profile = profile

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return self.profile if self.profile is not None and self.profile.user_id == user_id else None


class World:
    def __init__(self, notifications: Optional[Notifications] = None,
                 profile: Optional[UserProfile] = UserProfile(user_id=USER, account_id=ACCOUNT)) -> None:
        self.db = EvalDb()
        self.marks = FirestoreDedupStore(db_client=self.db, collection_name="marks", ttl_seconds=604800)
        self.store = FirestoreProjectStore(self.db, "projects")
        self.sessions = ProjectSessionService(self.store, draw_key=lambda: "amber-falcon-river")
        self.notifications = notifications or Notifications()
        self.ensured: List[str] = []
        self.task = ProjectDraftEventTask(
            store=self.store, marks=self.marks, users=Users(profile), notification_service=self.notifications,
            ensure_agents=self._ensure, empty_answer_reporter=BackgroundEmptyAnswerReporter(alert_sink=None))

    async def _ensure(self, user_id: str) -> None:
        self.ensured.append(user_id)

    async def run(self, event: ProjectDraftEvent) -> tuple:
        return await self.task({"task_type": "project_draft_event", **event.model_dump(mode="json")}, {})


def _event(kind: ProjectDraftKind = ProjectDraftKind.ATTACH, result: DraftEventResult = DraftEventResult.DONE,
           outcome: str = "applied", reply: str = "Module `catalogue` is attached.", **kw: Any) -> ProjectDraftEvent:
    return draft_event(draft(kind, **kw), "ab12", result, outcome, reply)


async def test_a_done_save_runs_one_turn_in_the_proposals_place_with_the_frame_and_the_keyed_event():
    world = World()
    assert await world.run(_event()) == ({"status": "told"}, 200)
    [run] = world.notifications.runs
    assert run.alert == "project garden-shed — the owner pressed Save on proposal ab12 (attach): done"
    kw = run.kwargs
    assert kw["system_alert_history"] == f"[System: {run.alert}]" and kw["framing_suffix"] == ""
    assert (kw["channel_id_override"], kw["platform_override"]) == ("C0SHED1", "slack")
    assert "project_slug" not in kw
    assert kw["turn_event"] == TurnEvent(
        header=render_event_header(ProjectDraftKind.ATTACH, SLUG, "ab12", DraftEventResult.DONE),
        lines=("Module catalogue:kind=tools is attached to project garden-shed.",
               "The reply the owner was shown: Module `catalogue` is attached."))
    assert (kw["kind"], kw["agent_id_override"], kw["origin_detail"], kw["suppress_transient_retry"]) == (
        NotificationKind.EXTERNAL_TASK, "smart_response_agent_usr-1", "project_draft_event", True)
    assert kw["fire_key"] == "draft:ab12:done" and (kw["user_id"], kw["account_id"]) == (USER, ACCOUNT)
    assert world.ensured == [USER]


async def test_an_owner_text_runs_in_the_projects_workroom():
    world = World()
    await world.run(_event(ProjectDraftKind.BRIEF, outcome="saved", reply=""))
    [run] = world.notifications.runs
    assert run.kwargs["project_slug"] == SLUG and "channel_id_override" not in run.kwargs
    assert run.kwargs["turn_event"].lines == ("Project garden-shed: the drafted Brief text is saved, in force from "
                                              "this turn on.",)


async def test_a_redelivery_or_the_same_outcome_queued_again_runs_nothing():
    world = World()
    event = _event()
    await world.run(event)
    assert await world.run(event) == ({"status": "already"}, 200)
    assert len(world.notifications.runs) == 1


async def test_a_turn_that_never_started_is_retried_and_runs_once_it_can():
    world = World(Notifications(results=[not_started("project_read_failed"), delivered()]))
    event = _event()
    assert await world.run(event) == ({"error": "not delivered"}, 503)
    assert await world.run(event) == ({"status": "told"}, 200)
    assert await world.run(event) == ({"status": "already"}, 200)
    assert len(world.notifications.runs) == 2


@pytest.mark.parametrize("result, line", [
    (failed_after_start(), "the turn started, not retried"),
    (NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error=EMPTY_ANSWER_ERROR, turn_started=True),
     "background_empty_answer path=project_draft_event"),
    (NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error="max_turns_exhausted", turn_started=True),
     "outcome=turn_cap_final"),
])
async def test_a_started_turn_is_final_whatever_it_did(result, line, caplog):
    world = World(Notifications(results=[result]))
    event = _event()
    with caplog.at_level(logging.INFO):
        assert await world.run(event) == ({"status": "told"}, 200)
    assert await world.run(event) == ({"status": "already"}, 200)
    assert len(world.notifications.runs) == 1
    assert any(line in r.getMessage() for r in caplog.records)


async def test_an_error_before_the_turn_releases_the_mark_and_raises():
    world = World(Notifications(raising=RuntimeError("router down")))
    event = _event()
    with pytest.raises(RuntimeError):
        await world.run(event)
    world.notifications.raising = None
    assert await world.run(event) == ({"status": "told"}, 200)


@pytest.mark.parametrize("profile", [None, UserProfile(user_id=USER, account_id=ACCOUNT, is_active=False),
                                     UserProfile(user_id=USER)])
async def test_no_active_profile_with_an_account_runs_nothing(profile):
    world = World(profile=profile)
    assert await world.run(_event()) == ({"status": "skipped"}, 200)
    assert world.notifications.runs == []


@pytest.mark.parametrize("payload", [{}, {"user_id": USER}, {"task_type": "project_draft_event", "code": "ab12"}])
async def test_a_body_that_is_not_an_event_is_refused(payload):
    world = World()
    assert await world.task(payload, {}) == ({"error": "not a project draft event"}, 400)


async def _switched(world: World) -> None:
    await world.sessions.create_project(USER, SLUG, "goal", MAIN)
    assert await world.store.set_execution(USER, SLUG, CHEAP, announce=True)


async def test_a_done_switch_posts_the_one_time_model_line_before_its_turn_and_claims_it():
    world = World()
    await _switched(world)
    await world.run(_event(ProjectDraftKind.MODEL))
    assert world.notifications.notices == [(UIMessage.PROJECT_MODEL_FROM_NOW, {
        "channel_id_override": "C0SHED1", "platform_override": "slack", "model": "openai · eco · low"})]
    assert not (await world.store.get_project(USER, SLUG)).model_notice
    assert len(world.notifications.runs) == 1


async def test_a_switch_whose_line_was_already_posted_or_was_refused_posts_none():
    world = World()
    await _switched(world)
    assert await world.store.claim_model_notice(USER, SLUG)       # the owner's own turn came first
    await world.run(_event(ProjectDraftKind.MODEL))
    refused = World()
    await _switched(refused)
    await refused.run(_event(ProjectDraftKind.MODEL, DraftEventResult.REFUSED, "stale", "Not done."))
    assert world.notifications.notices == [] and refused.notifications.notices == []
    assert (await refused.store.get_project(USER, SLUG)).model_notice


async def test_a_model_line_that_fails_is_logged_and_the_turn_goes_on(caplog):
    world = World(Notifications(notice_sent=False))
    await _switched(world)
    with caplog.at_level(logging.WARNING):
        assert await world.run(_event(ProjectDraftKind.MODEL)) == ({"status": "told"}, 200)
    assert any("model notice of garden-shed was not delivered" in r.getMessage() for r in caplog.records)
    broken = World()          # no such project: the claim reads nothing and posts nothing
    assert await broken.run(_event(ProjectDraftKind.MODEL)) == ({"status": "told"}, 200)
    assert broken.notifications.notices == []


async def test_a_model_line_whose_claim_raises_is_logged_and_the_turn_goes_on(caplog, monkeypatch):
    world = World()

    async def boom(*_: Any) -> bool:
        raise RuntimeError("store down")

    monkeypatch.setattr(world.store, "claim_model_notice", boom)
    with caplog.at_level(logging.ERROR):
        assert await world.run(_event(ProjectDraftKind.MODEL)) == ({"status": "told"}, 200)
    assert any("model notice of garden-shed not posted" in r.getMessage() for r in caplog.records)


async def test_a_switch_event_without_a_place_posts_no_line():
    world = World()
    await _switched(world)
    event = _event(ProjectDraftKind.MODEL).model_copy(update={"channel": None})
    await world.run(event)
    assert world.notifications.notices == [] and world.notifications.runs[0].kwargs["project_slug"] == SLUG


async def test_a_done_save_names_the_press_as_the_runs_draft_press_input():
    from src.domain.run_inputs import draft_press_input
    world = World()
    event = _event()
    await world.run(event)
    [run] = world.notifications.runs
    assert run.kwargs["run_inputs"] == (draft_press_input(event.label(), run.kwargs["turn_event"].lines),)
