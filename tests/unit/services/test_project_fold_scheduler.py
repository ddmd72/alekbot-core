"""`ProjectFoldScheduler` (PROJECT_CHANNELS_RFC §5.5, Triggers): the real `FirestoreProjectStore` on `kit_db` and the real
`GcpTaskQueue` over the dedup Cloud Tasks client; assertions are on the tasks created."""
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.llm import CacheLifetime
from src.domain.project import Project, ProjectExecutionSetting, ProjectTurnDraft, RequestFrame, TurnKind
from src.domain.project_fold_task_keys import FOLD_DEADLINE_S, FOLD_TASK, FoldTrigger
from src.domain.user import PerformanceTier
from src.services.project_fold_scheduler import ProjectFoldScheduler
from tests.support.recording_task_queue import make_task_queue

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
async def world(kit_db, monkeypatch):
    monkeypatch.delenv("PROJECT_FOLD_IDLE_S", raising=False)
    monkeypatch.delenv("PROJECT_FOLD_CEILING_TOKENS", raising=False)
    store = FirestoreProjectStore(kit_db(indexes=INDEXES_FILE, groups={"eval_projects": "development_projects"}),
                                  "eval_projects")
    await store.create_project(Project(
        user_id="u1", slug="demo-project", template="goal", created_at=T0, provenance_key="amber-falcon-river",
        execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)), state_snapshot="# S")
    queue, client = make_task_queue()
    return store, ProjectFoldScheduler(queue, store), client


async def _turn(store, prompt_tokens=None, kind=TurnKind.OWNER):
    n = (await store.get_project("u1", "demo-project")).session.next_seq
    draft = ProjectTurnDraft(kind=kind, created_at=T0, started_at=T0, text=f"Owner message {n}", answer="ok",
                             prompt_text="ok", prompt_tokens=prompt_tokens)
    return await store.append_turn("u1", "demo-project", draft, f"turn-{n}")


def _tasks(client) -> List[Dict[str, Any]]:
    out = []
    for request in client.create_task_requests:
        task = request["task"]
        out.append({"body": client.created_bodies()[len(out)], "deadline": task["dispatch_deadline"].seconds,
                    "delay": task["schedule_time"].seconds - time.time() if "schedule_time" in task else 0,
                    "name": task["name"]})
    return out


async def test_an_owner_turn_enqueues_the_idle_fold_after_the_default_delay(world):
    store, scheduler, client = world
    turn = await _turn(store, prompt_tokens=1000)
    await scheduler.after_owner_turn("u1", "demo-project", turn)
    [task] = _tasks(client)
    assert task["body"]["task_type"] == FOLD_TASK
    assert {k: task["body"][k] for k in ("user_id", "slug", "generation", "trigger", "seq")} == {
        "user_id": "u1", "slug": "demo-project", "generation": 0, "trigger": "idle", "seq": turn.seq}
    assert 7490 < task["delay"] <= 7500 and task["deadline"] == FOLD_DEADLINE_S


async def test_the_idle_delay_is_the_one_the_scheduler_was_built_with(world):
    # The knob is read in composition (REQ-ARCH-17); an unparsable value is its default there (test_project_setup.py).
    store, default, client = world
    built = ProjectFoldScheduler(default._queue, store, idle_s=600)
    await built.after_owner_turn("u1", "demo-project", await _turn(store))
    await default.after_owner_turn("u1", "demo-project", await _turn(store))
    first, second = _tasks(client)
    assert 590 < first["delay"] <= 600 and 7490 < second["delay"] <= 7500


@pytest.mark.parametrize("tokens,ceiling_tokens,ceiling", [(150_001, None, True), (150_000, None, False),
                                                           (None, None, False), (5_001, 5000, True),
                                                           (4_000, 5000, False)])
async def test_a_prompt_over_the_ceiling_also_enqueues_the_ceiling_fold_at_once(world, tokens, ceiling_tokens,
                                                                                ceiling):
    store, scheduler, client = world
    if ceiling_tokens is not None:   # the ceiling the scheduler was built with (composition reads the knob)
        scheduler = ProjectFoldScheduler(scheduler._queue, store, ceiling_tokens=ceiling_tokens)
    await scheduler.after_owner_turn("u1", "demo-project", await _turn(store, prompt_tokens=tokens))
    triggers = [t["body"]["trigger"] for t in _tasks(client)]
    assert triggers == (["idle", "ceiling"] if ceiling else ["idle"])
    if ceiling:
        assert _tasks(client)[1]["delay"] == 0 and _tasks(client)[1]["deadline"] == FOLD_DEADLINE_S


async def test_a_redelivered_turn_enqueues_its_folds_once(world):
    store, scheduler, client = world
    turn = await _turn(store, prompt_tokens=200_000)
    await scheduler.after_owner_turn("u1", "demo-project", turn)
    await scheduler.after_owner_turn("u1", "demo-project", turn)
    assert [body["trigger"] for _, body in client.worker_tasks()] == ["idle", "ceiling"]


@pytest.mark.parametrize("trigger", [FoldTrigger.NEW, FoldTrigger.UNBIND])
async def test_a_requested_fold_runs_at_once_keyed_by_the_last_seq(world, trigger):
    store, scheduler, client = world
    await _turn(store)
    await _turn(store, kind=TurnKind.BACKGROUND)
    assert await scheduler.request("u1", "demo-project", trigger) is True
    [task] = _tasks(client)
    assert task["body"]["trigger"] == trigger.value and task["body"]["seq"] == 2 and task["delay"] == 0
    assert task["deadline"] == FOLD_DEADLINE_S
    assert await scheduler.request("u1", "demo-project", trigger) is True        # already queued: one task
    assert len(_tasks(client)) == 1


async def test_triggers_of_one_turn_get_distinct_task_names(world):
    store, scheduler, client = world
    turn = await _turn(store, prompt_tokens=200_000)
    await scheduler.after_owner_turn("u1", "demo-project", turn)
    await scheduler.request("u1", "demo-project", FoldTrigger.NEW)
    assert len({t["name"] for t in _tasks(client)}) == 3


async def test_no_project_enqueues_nothing(world):
    store, scheduler, client = world
    turn = await _turn(store)
    await scheduler.after_owner_turn("u1", "other", turn)
    assert await scheduler.request("u1", "other", FoldTrigger.NEW) is False
    assert client.create_task_requests == []


async def test_a_failed_enqueue_is_logged_and_never_raised(world, monkeypatch, caplog):
    store, scheduler, client = world

    def refuse(request, **kwargs):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(client, "create_task", refuse)
    await scheduler.after_owner_turn("u1", "demo-project", await _turn(store))
    assert await scheduler.request("u1", "demo-project", FoldTrigger.NEW) is False
    assert sum("fold not enqueued" in r.getMessage() and r.levelname == "ERROR" for r in caplog.records) == 2


async def test_the_delay_and_the_ceiling_are_the_constructor_values(world):
    store, _, client = world
    queue, client = make_task_queue()
    scheduler = ProjectFoldScheduler(queue, store, idle_s=600, ceiling_tokens=5000)
    await scheduler.after_owner_turn("u1", "demo-project", await _turn(store, prompt_tokens=5001))
    await scheduler.after_owner_turn("u1", "demo-project", await _turn(store, prompt_tokens=5000))
    tasks = _tasks(client)
    assert [t["body"]["trigger"] for t in tasks] == ["idle", "ceiling", "idle"]
    assert 590 < tasks[0]["delay"] <= 600 and tasks[1]["delay"] == 0


def _frame(adapter_name: str | None, model: str = "", generation: int | None = 0) -> RequestFrame:
    """The turn's stored frame, its keep-alive interval the real adapter's for the model (Claude's `long` lifetime)."""
    from src.adapters.claude_adapter import ClaudeAdapter
    from src.adapters.gemini_adapter import GeminiAdapter
    from src.adapters.openai_adapter import OpenAIAdapter
    adapters = {"claude": lambda: ClaudeAdapter(api_key="test-key"),
                "openai": lambda: OpenAIAdapter(api_key="test-key"),
                "gemini": lambda: object.__new__(GeminiAdapter)}
    interval = adapters[adapter_name]().cache_keepalive_s(model, CacheLifetime.LONG) if adapter_name else None
    return RequestFrame(owner_seq=1, provider=adapter_name or "claude", model=model or "claude-opus-5-5",
                        thinking_effort="high", system_prompt="SYSTEM", saved_at=T0, generation=generation,
                        generation_key="amber-falcon-river", keepalive_s=interval)


@pytest.mark.parametrize("frame, keepalive_on, delay", [
    (_frame("claude", "claude-opus-5-5"), True, 6300),     # one ping at 0:55, warm to 1:55, fold at 1:45
    (_frame("openai", "gpt-6.1-sol"), True, 7200),         # pings to 1:40, warm to 2:10, fold at 2:00
    (_frame("claude", "claude-opus-5-5"), False, 3000),    # no ping: warm to 1:00 from the turn, fold at 0:50
    (_frame("openai", "gpt-6.1-sol"), False, 1200),        # no ping: warm to 0:30, fold at 0:20
    (_frame("claude", "claude-opus-5-5", generation=None), True, 3000),   # a frame no chain starts from: no ping
    (_frame("gemini", "gemini-3-pro"), True, 7500),        # no keep-alive interval: the default
    (_frame("openai", "gpt-5.4-mini"), True, 7500),        # 24-hour retention: no interval, the default
    (None, True, 7500),                                    # no stored frame: the default
])
async def test_the_idle_fold_runs_by_the_providers_cache_schedule(world, frame, keepalive_on, delay):
    store, scheduler, client = world
    scheduler = ProjectFoldScheduler(scheduler._queue, store, keepalive_enabled=lambda: keepalive_on)
    await scheduler.after_owner_turn("u1", "demo-project", await _turn(store), frame)
    [task] = _tasks(client)
    assert task["body"]["trigger"] == "idle" and delay - 10 < task["delay"] <= delay


async def test_the_idle_override_wins_over_the_cache_schedule(world):
    store, scheduler, client = world
    scheduler = ProjectFoldScheduler(scheduler._queue, store, idle_s=600, keepalive_enabled=lambda: True)
    await scheduler.after_owner_turn("u1", "demo-project", await _turn(store), _frame("claude", "claude-opus-5-5"))
    [task] = _tasks(client)
    assert 590 < task["delay"] <= 600
