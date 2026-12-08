"""`ProjectFoldTask` and the fold's corrected retry (decisions/project_fold_cached_retry.md): the task hands the agent its
own checks (`check`, `apply_fold` over the inputs it read), so the agent judges every answer as the task would; a fold
that still ends with no applicable answer — the agent refused a retry or ran out of them (`fold_invalid_output`), or the
task's own check after the call refuses — ends `failed` with ONE ops alert naming the user, the slug and why. A failed
post never changes the outcome; no other outcome alerts.

The world is `test_project_fold_task.World`: the real `FirestoreProjectStore` on `kit_db`, the in-memory workspace under
the real `WorkspaceService`, the shipped packages and a scripted fold call."""
import json
from typing import Any, List

from src.domain.agent import AgentResponse
from src.domain.project_fold import parse_fold_output
from src.services.project_fold_task import ProjectFoldTask
from tests.unit.services.test_project_fold_task import PACKAGES, SLUG, U, _closed, _fold, _success, _world

REFUSED = "Agent failed. Last error: fold_invalid_output: no retry (cache_miss); the first call read 70% of its input " \
          "from cache on claude/model-perf; the answer failed: not_json"
EXHAUSTED = "Agent failed. Last error: fold_invalid_output: retries exhausted (3 calls); the first call read 90% of " \
            "its input from cache on claude/model-perf; the last answer failed: heading_missing"


# The check a status outside the project type's list fails.
CODE = "status_unknown"


class Sink:
    def __init__(self, fail: bool = False) -> None:
        self.posted: List[str] = []
        self.fail = fail

    async def post(self, text: str) -> None:
        self.posted.append(text)
        if self.fail:
            raise RuntimeError("webhook down")


def _with_sink(world: Any, sink: Sink) -> None:
    """The world's task, built again with the ops alert sink (the rest as `World` builds it)."""
    world.task = ProjectFoldTask(
        store=world.store, files=world.files, packages=PACKAGES, run_fold=world._run_fold, user_repo=world.users,
        notifications=world, agent_budget_s=1320, clock=lambda: world.now, monotonic=lambda: world.mono,
        nonce=lambda: "n0nce0001", alert_sink=sink)


def _failed(error: str) -> AgentResponse:
    return AgentResponse.failure(task_id="t", agent_id="project_fold_agent_u1", error=error)


async def test_the_task_hands_the_agent_its_own_checks_over_the_inputs_it_read(kit_db):
    world = await _world(kit_db)
    seen: List[Any] = []
    scripted = world._run_fold

    async def run_fold(user_id, account_id, slug, seqs, blocks, live_state, check=None):
        seen.append(check)
        return await scripted(user_id, account_id, slug, seqs, blocks, live_state, check)

    world.task._run_fold = run_fold
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    [check] = seen
    assert check is not None
    assert list(check(parse_fold_output(json.dumps(_fold())))) == []
    refused = check(parse_fold_output(json.dumps(_fold(status="won"))))
    assert refused and {v.check.value for v in refused} == {CODE}


async def test_a_refused_retry_ends_failed_with_one_alert_naming_the_slug_and_the_reason(kit_db):
    world = await _world(kit_db)
    sink = Sink()
    _with_sink(world, sink)
    world.answers = [_failed(REFUSED)]
    assert await world.deliver() == ({"status": "failed"}, 200)
    [alert] = sink.posted
    assert f"slug={SLUG}" in alert and f"user={U[:8]}" in alert
    assert "fold_invalid_output" in alert and "no retry (cache_miss)" in alert and "70%" in alert
    assert await world.store.get_pending_fold(U, SLUG) is None


async def test_exhausted_retries_end_failed_with_one_alert(kit_db):
    world = await _world(kit_db)
    sink = Sink()
    _with_sink(world, sink)
    world.answers = [_failed(EXHAUSTED)]
    assert await world.deliver() == ({"status": "failed"}, 200)
    [alert] = sink.posted
    assert "retries exhausted (3 calls)" in alert and "heading_missing" in alert and f"slug={SLUG}" in alert


async def test_the_tasks_own_check_after_the_call_alerts_once_by_code(kit_db):
    world = await _world(kit_db)
    sink = Sink()
    _with_sink(world, sink)
    world.answers = [_fold(status="won")]
    assert await world.deliver() == ({"status": "failed"}, 200)
    [alert] = sink.posted
    assert f"slug={SLUG}" in alert and alert.endswith(f"the answer failed the checks after the call: {CODE}")


async def test_a_failing_alert_post_changes_nothing(kit_db):
    world = await _world(kit_db)
    sink = Sink(fail=True)
    _with_sink(world, sink)
    world.answers = [_failed(REFUSED)]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert len(sink.posted) == 1


async def test_no_alert_on_success_nor_on_a_retryable_or_stale_outcome(kit_db):
    world = await _world(kit_db)
    sink = Sink()
    _with_sink(world, sink)
    world.answers = [RuntimeError("provider down")]
    assert await world.deliver(retry=0) == ({"status": "retry"}, 503)
    world.answers = [_failed("Agent failed. Last error: fold_stale_frame: detail")]
    assert await world.deliver() == ({"status": "stale_frame"}, 200)
    world.answers = [_success(_fold())]
    assert (await world.deliver())[0]["status"] == "folded"
    assert sink.posted == []


async def test_on_the_close_fold_the_agents_check_reads_the_status_as_the_close_sets_it(kit_db):
    """The task writes the close's outcome over whatever status the model proposed; the check the agent runs does the
    same, so a proposed status the close replaces never costs a retry."""
    world = await _world(kit_db)
    await world.store.archive_project(U, SLUG, _closed("dropped"))
    seen: List[Any] = []
    scripted = world._run_fold

    async def run_fold(user_id, account_id, slug, seqs, blocks, live_state, check=None):
        seen.append(check)
        return await scripted(user_id, account_id, slug, seqs, blocks, live_state, check)

    world.task._run_fold = run_fold
    world.answers = [_fold(status="won")]
    assert await world.deliver("close") == ({"status": "folded"}, 200)
    [check] = seen
    assert list(check(parse_fold_output(json.dumps(_fold(status="won"))))) == []
    no_status = {k: v for k, v in _fold().items() if k != "status"}
    assert list(check(parse_fold_output(json.dumps(no_status)))) == []
