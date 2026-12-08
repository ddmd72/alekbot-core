"""`build_projects` reads the fold's two knobs once (REQ-ARCH-17: no environment read in services) and hands them to
the scheduler; the assertions are on the tasks the built scheduler creates (the real `GcpTaskQueue` on the dedup Cloud
Tasks client, the real project store on `EvalDb`)."""
import time
from datetime import datetime, timezone

import pytest

from src.composition.project_setup import (
    FOLD_CEILING_ENV,
    FOLD_IDLE_ENV,
    build_projects,
    fold_knob,
    project_default_source,
)
from src.domain.provider_catalogue import ProviderCatalogue
from src.config.environment import EnvironmentConfig
from src.domain.project import ProjectExecutionSetting, ProjectTurnDraft, TurnKind
from src.domain.user import PerformanceTier
from tests.support.firestore_eval import EvalDb
from tests.support.recording_task_queue import make_task_queue

T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("raw,expected", [(None, 77), ("", 77), ("  ", 77), ("120", 120), ("0", 0), ("soon", 77),
                                          ("-5", 77)])
def test_a_fold_knob_is_a_whole_number_or_the_default(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("DEMO_FOLD_KNOB", raising=False)
    else:
        monkeypatch.setenv("DEMO_FOLD_KNOB", raw)
    assert fold_knob("DEMO_FOLD_KNOB", 77) == expected


async def _enqueued(monkeypatch, env, prompt_tokens):
    for name in (FOLD_IDLE_ENV, FOLD_CEILING_ENV):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    queue, client = make_task_queue()
    projects = build_projects(EvalDb(), EnvironmentConfig(), session_store=object(), task_queue=queue)
    await projects.sessions.create_project("u1", "demo-project", "goal", ProjectExecutionSetting(
        provider="claude", tier=PerformanceTier.PERFORMANCE))
    turn = await projects.store.append_turn("u1", "demo-project", ProjectTurnDraft(
        kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="Owner message 1", answer="ok", prompt_text="ok",
        prompt_tokens=prompt_tokens), "turn-1")
    assert projects.fold_scheduler is not None
    await projects.fold_scheduler.after_owner_turn("u1", "demo-project", turn)
    out = []
    for request, body in zip(client.create_task_requests, client.created_bodies()):
        task = request["task"]
        delay = task["schedule_time"].seconds - time.time() if "schedule_time" in task else 0
        out.append((body["trigger"], delay))
    return out


async def test_without_the_knobs_the_scheduler_gets_the_defaults(monkeypatch):
    tasks = await _enqueued(monkeypatch, {}, prompt_tokens=150_001)
    assert [t for t, _ in tasks] == ["idle", "ceiling"] and 7490 < tasks[0][1] <= 7500
    assert [t for t, _ in await _enqueued(monkeypatch, {}, prompt_tokens=150_000)] == ["idle"]


async def test_the_knobs_reach_the_scheduler(monkeypatch):
    env = {FOLD_IDLE_ENV: "600", FOLD_CEILING_ENV: "5000"}
    tasks = await _enqueued(monkeypatch, env, prompt_tokens=5_001)
    assert [t for t, _ in tasks] == ["idle", "ceiling"] and 590 < tasks[0][1] <= 600
    assert [t for t, _ in await _enqueued(monkeypatch, env, prompt_tokens=4_000)] == ["idle"]


def test_without_a_task_queue_there_is_no_scheduler():
    assert build_projects(EvalDb(), EnvironmentConfig(), session_store=object()).fold_scheduler is None


def _commands(monkeypatch, knob):
    from src.composition.project_setup import VISIBILITY_CHECK_KNOB, build_project_commands
    if knob is None:
        monkeypatch.delenv(VISIBILITY_CHECK_KNOB, raising=False)
    else:
        monkeypatch.setenv(VISIBILITY_CHECK_KNOB, knob)
    projects = build_projects(EvalDb(), EnvironmentConfig(), session_store=object(), task_queue=make_task_queue()[0])

    async def _noop(*_a, **_k):
        return None
    return build_project_commands(
        projects, workspace=object(), workspace_store=object(), bindings=object(), session_store=object(),
        route=_noop, batch_size=_noop, notification_state=object(), slack_client=object(), main_setting=_noop)


@pytest.mark.parametrize("knob", [None, "", "0", "true"])
def test_the_channel_visibility_check_is_off_unless_the_knob_is_1(monkeypatch, knob):
    assert _commands(monkeypatch, knob)._channel_info is None


def test_the_knob_1_wires_the_slack_channel_info_adapter(monkeypatch):
    from src.adapters.slack.channel_info_adapter import SlackChannelInfoAdapter
    assert isinstance(_commands(monkeypatch, "1")._channel_info, SlackChannelInfoAdapter)


@pytest.mark.parametrize("env, delay", [
    ({}, 6300),                                     # Claude, keep-alive on: the fold at 1:45
    ({"PROJECT_CACHE_KEEPALIVE": "0"}, 3000),       # the kill switch reaches the scheduler: the fold at 0:50
    ({FOLD_IDLE_ENV: "600"}, 600),                  # the manual lever wins over the cache schedule
])
async def test_the_built_scheduler_times_the_idle_fold_by_the_frame_the_switch_and_the_lever(monkeypatch, env, delay):
    from src.domain.project import RequestFrame
    for name in (FOLD_IDLE_ENV, FOLD_CEILING_ENV, "PROJECT_CACHE_KEEPALIVE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    queue, client = make_task_queue()
    projects = build_projects(EvalDb(), EnvironmentConfig(), session_store=object(), task_queue=queue)
    await projects.sessions.create_project("u1", "demo-project", "goal", ProjectExecutionSetting(
        provider="claude", tier=PerformanceTier.PERFORMANCE))
    turn = await projects.store.append_turn("u1", "demo-project", ProjectTurnDraft(
        kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="Owner message 1", answer="ok", prompt_text="ok"),
        "turn-1")
    frame = RequestFrame(owner_seq=1, provider="claude", model="claude-opus-5-5", thinking_effort="high",
                         system_prompt="SYSTEM", saved_at=T0, generation=0, generation_key="amber-falcon-river",
                         keepalive_s=3300)
    assert projects.fold_scheduler is not None
    await projects.fold_scheduler.after_owner_turn("u1", "demo-project", turn, frame)
    [request] = client.create_task_requests
    assert delay - 10 < request["task"]["schedule_time"].seconds - time.time() <= delay


# ---- the setting a project created by `$project` runs on (owner decision 2026-12-08) ----

def _catalogue(*registered: str) -> ProviderCatalogue:
    return ProviderCatalogue(allowed_providers={"smart": ("claude", "openai", "gemini")},
                             models={p: {"performance": f"{p}-large"} for p in registered})


async def _main(user_id: str) -> ProjectExecutionSetting:
    return ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED, thinking_effort="low")


async def test_a_new_project_runs_on_openai_at_performance_with_effort_medium():
    setting = await project_default_source(_main, _catalogue("claude", "openai"))("u1")

    assert setting == ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE,
                                              thinking_effort="medium")


async def test_without_openai_here_a_new_project_takes_the_owners_main_setting():
    assert await project_default_source(_main, _catalogue("claude", "gemini"))("u1") == await _main("u1")
