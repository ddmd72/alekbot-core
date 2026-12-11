"""The main chat's Smart requests, pinned byte for byte (PROJECT_CHANNELS_RFC §5.3, one prefix per project generation).

The project's prefix work changes only project runs: the owner's rule is that the main chat's caching does not change.
This golden file was written from the code before that work and holds what a real Smart sends to its model in the main
chat for each kind of run: the owner's own turn, a reminder, an external task's alert (its history form differs from
the live one), a draft event (a `TurnEvent`) and the daily email review (an `email_for_triage` block). Every run goes
the way production sends it: the owner's turn as the chat handler delivers it, every other run through the real
`UserNotificationService.notify` into the owner's primary chat, the pairs stored in the real session store and read back
through the real `ProjectHistoryReader`. Each run's model first calls a tool (`use_skill`) and then answers, so both
requests of a run are pinned: the first, and the one the tool loop sends with the call and its result.

Only what a run cannot pin is normalised: the time stamp in front of a user message (it is the live clock) and the
nonce of the untrusted email wrapper (drawn per run). `UPDATE_GOLDEN=1` rewrites the file from the current code; the
diff of such a rewrite is read by the reviewer, never taken on trust.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.firestore_session_store import FirestoreSessionStore
from src.composition.project_history_reader import ProjectHistoryReader
from src.domain.agent import AgentStatus
from src.domain.local_time import local_stamp
from src.domain.notification_kind import NotificationKind
from src.domain.turn_event import TurnEvent
from src.domain.user import UserBotConfig
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.services.execute_reminder_task import REMINDER_FRAMING_SUFFIX
from src.services.project_session_service import ProjectSessionService
from src.services.project_session_target import ProjectSessionTarget
from src.services.user_notification_service import UserNotificationService
from tests.support.denied_profile import coordinator_denying
from tests.support.fact_review_world import FakeChannelBindings, FakeNotificationState
from tests.support.firestore_eval import EvalDb
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.support.tool_e2e import smart_message, smart_rig
from tests.unit.agents.core.turn_key_world import KEY, ProjectPromptBuilder

GOLDEN = Path(__file__).with_name("smart_main_chat_golden.json")
USER, ACCOUNT, ZONE = "usr-1", "acc-1", "Europe/Lisbon"
PRIMARY = "D0PRIMARY"
OWN = "Alex wants the shed roof fixed before the rain"
PARTS = ["active_reminders { shed check }"]
EMAIL = [{"id": "m-1", "from": "Kim <kim@example.com>", "subject": "Garden plan 2026/27",
          "snippet": "The north bed goes in first; roses in March."}]
_NONCE = re.compile(r'nonce="[0-9a-f]+"')


class _Skills:
    async def list_skills(self, user_id, project_type=None):
        from src.domain.skill import Skill
        return [Skill(name="shed-check", description="When the shed is checked after a storm",
                      body="Look at the roof first.", version=1)]

    async def draft(self, user_id, skill, changes):    # pragma: no cover - no run here drafts
        raise AssertionError("no draft in the golden runs")


class _ProjectTexts:
    def brief_heading(self, project_type: str) -> str:   # pragma: no cover - the main chat has no project
        return "Brief"


class _NoPlace:
    async def place(self, *args):
        return None


class _NoJobs:
    async def list_running(self, user_id):
        return []


ANSWER = json.dumps({"full_response": "Roof first, then the door.", "response_summary": "Roof first.",
                     "rich_content": None, "link_list": []})


class _Channel:
    """A response channel that keeps every text it was given."""

    def __init__(self) -> None:
        self.texts: List[str] = []

    async def send_long_text(self, text: str, **kwargs) -> dict:
        self.texts.append(text)
        return {"ts": "1"}


class _Channels:
    def __init__(self) -> None:
        self.channels: Dict[tuple, _Channel] = {}

    def create(self, platform: str, channel_id: str) -> _Channel:
        return self.channels.setdefault((platform, channel_id), _Channel())


class _MainChat:
    """The owner's main chat: a session store, the history reader Smart reads through, notify into the primary."""

    def __init__(self) -> None:
        db = EvalDb()
        self.chat = FirestoreSessionStore(db, collection_prefix="eval_")
        sessions = ProjectSessionService(FirestoreProjectStore(db, "eval_projects"), draw_key=lambda: KEY)
        self.reader = ProjectHistoryReader(self.chat, sessions)
        self.state = FakeNotificationState(datetime(2026, 11, 2, tzinfo=timezone.utc))
        self.requests: List[List[Any]] = []
        self.notify = UserNotificationService(
            state_repo=self.state, channel_factory=_Channels(), coordinator=self,
            notification_sla=NOTIFICATION_SLA, session_store=self.chat,
            project_target=ProjectSessionTarget(FakeChannelBindings(), sessions))

    def smart(self, llm):
        return smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder(PARTS), session_store=self.reader,
                         user_timezone=ZONE, coordinator=coordinator_denying({}),
                         user_config=UserBotConfig(external_tasks_enabled=True), skill_service=_Skills(),
                         project_texts=_ProjectTexts(), project_management=_NoPlace(), long_turn_registry=_NoJobs(),
                         turn_key_source=lambda: KEY)

    async def route_message(self, message):
        """The coordinator notify routes to: one real Smart over a one-answer script."""
        return await self._run(message)

    async def _run(self, message):
        llm = ScriptedLLM([tools(("use_skill", {"name": "shed-check"})),
                           tools(("deliver_response", {"response": ANSWER}))])
        response = await self.smart(llm).execute(message)
        assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
        assert len(llm.requests) == 2
        self.requests.append(list(llm.requests))
        return response

    async def owner_turn(self):
        await self._run(smart_message(OWN, user_id=USER, account_id=ACCOUNT, session_id=f"{USER}:C0MAIN",
                                      origin_platform="slack", origin_channel_id="C0MAIN",
                                      metadata={"channel_type": "im"}))

    async def background(self, alert: str, **kw):
        result = await self.notify.notify(USER, ACCOUNT, alert, agent_id_override=f"smart_response_agent_{USER}", **kw)
        assert result.delivered is True


def _plain(request) -> Dict[str, Any]:
    """The request as data, with the live time stamps and the email wrapper's nonce normalised."""
    def text(message, part) -> str:
        value = part.text or ""
        if message.role == "user" and message.created_at:
            value = value.replace(f"[{local_stamp(message.created_at, ZONE)}] ", "[STAMP] ")
        return _NONCE.sub('nonce="NONCE"', value)

    return {
        "model": request.model_name, "thinking": request.thinking, "turn_key": request.turn_key,
        "system": _NONCE.sub('nonce="NONCE"', request.system_instruction or ""),
        "tools": request.tools, "response_schema": request.response_schema,
        "messages": [{"role": m.role, "parts": [
            {"text": text(m, p), "turn_local": p.turn_local,
             "tool_call": p.tool_call.model_dump(mode="json") if p.tool_call is not None else None,
             "tool_response": p.tool_response, "file_data": p.file_data} for p in m.parts]}
            for m in request.messages],
    }


async def _runs() -> Dict[str, Any]:
    main = _MainChat()
    await main.state.save_primary(USER, "slack", PRIMARY)
    await main.owner_turn()
    await main.background("The reminder «check the shed roof» is due now.", kind=NotificationKind.REMINDER,
                          framing_suffix=REMINDER_FRAMING_SUFFIX, origin_detail="execute_reminder",
                          fire_key="reminder:n1@2026-11-02T09:00:00+00:00")
    await main.background("External task t-1 for «price the roofing felt» ended. Note: tell Alex the price.",
                          kind=NotificationKind.EXTERNAL_TASK,
                          system_alert_summary="External task t-1 for price the roofing felt ended",
                          system_alert_history="External task t-1 for «price the roofing felt» ended.",
                          origin_detail="external_task_deliver")
    await main.background("Draft d-1 saved.", kind=NotificationKind.INTERACTIVE, framing_suffix="",
                          system_alert_history="[System: Draft d-1 saved.]",
                          turn_event=TurnEvent(header="The owner saved draft d-1", lines=("Brief: a dry shed",)),
                          origin_detail="project_draft_event", fire_key="draft:d-1:done")
    await main.background("Daily email review: one new email.", kind=NotificationKind.DAILY_DIGEST,
                          email_for_triage=EMAIL, origin_detail="daily_email_review")
    names = ["owner_turn", "reminder", "external_task", "draft_event", "daily_email_review"]
    assert len(main.requests) == len(names)
    return {name: [_plain(r) for r in requests] for name, requests in zip(names, main.requests)}


async def test_the_main_chats_smart_requests_are_the_golden_ones():
    runs = json.loads(json.dumps(await _runs(), ensure_ascii=False))
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(runs, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert sorted(runs) == sorted(golden)
    for name in golden:
        assert runs[name] == golden[name], name
    # The main chat never marks a part turn-local: its requests are laid out as before the project's cache layout.
    assert not any(p["turn_local"] for run in runs.values() for request in run for m in request["messages"]
                   for p in m["parts"])
    # The second request carries the skill call and its result.
    assert all("shed-check" in json.dumps(run[1]["messages"][-2:]) for run in runs.values())
