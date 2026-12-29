"""A plan's independent check from the coach's `plan` to the plan in force (COACHING_PLATFORM_RFC §5.3.6, §13 P15): the
write service queues the check, the `coaching_plan_check` task runs it, and the coach answers, asks again or goes on
unchecked.

Real: the write service, the queue's enqueuer, the task, the readers, the checker agent and the resolution of the
project's execution setting, over the store kit, the real project store and user store on one database, with the toy
type. Scripted: the providers' answers and the task queue (`RecordingDispatch`), whose tasks the test delivers itself,
a redelivery included. Every value is invented; the toy's subject is balance drills."""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import pytest

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.composition.coaching_checker_setup import build_plan_checker
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.api import ChecklistItem, ChecklistKind, Milestone, PackContent, PackSpec, StepUse
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.names import COMMON_TEXT
from src.domain.coaching.store_calls import CommitNames, CommitWrites
from src.domain.exceptions import LLMServerError
from src.domain.project import BACKGROUND_EXECUTION, Project, ProjectArchive, ProjectExecutionSetting
from src.domain.skill import Skill
from src.domain.user import UserBotConfig, UserProfile
from src.infrastructure.agent_config import COACHING_PLAN_CHECKER
from src.services.coaching.engine_reader import EngineReader
from src.services.coaching.plan_check_queue import CHECK_DEADLINE_S, FIRST_UNIT_WAIT_S, PlanCheckQueue
from src.services.coaching.plan_check_task import MAX_CHECK_DELIVERIES, PlanCheckTask
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import PROJECTS, SLUG, USER, value
from tests.unit.agents.test_coaching_plan_checker_agent import CLAUDE, FINDING, GROK, CheckerPrompt, CheckerRig, answer
from tests.unit.coaching.day_world import ACCOUNT, EMPTY, RecordingDispatch
from tests.unit.coaching.test_coaching_write_service import FRAME_A, FRAME_B, _toy_steps
from tests.unit.coaching.write_world import DAY, MORNING, REGISTRY, ZONE, World, item, programme_item

FINDINGS = "coaching_code_findings"
FIRST, LATER = BACKGROUND_EXECUTION.provider, CLAUDE.provider       # who a first delivery asks, and a redelivery
UNIT_PLAN = {"kind": "unit_plan", "for_": "u1", "outline": [{"drill": "toy stand"}], "in_force": True}


class Skills:
    """The user's visible skills by name (`SkillFileResolver.read_skill`)."""

    def __init__(self, **bodies: str) -> None:
        self.bodies = bodies

    async def read_skill(self, user_id: str, name: str) -> Optional[Tuple[Skill, Dict[str, str]]]:
        body = self.bodies.get(name.replace("-", "_"))
        return (Skill(name=name, description="toy skill", body=body), {}) if body else None


class CheckWorld(World):
    """`World` with the checker behind it: its queue, its task, a project and its owner."""

    def __init__(self, kit_db: Any) -> None:
        super().__init__(kit_db)
        self.queue = RecordingDispatch()
        self.writes = CoachingWriteService(self.store, REGISTRY, self.dispatch.dispatch, clock=self.clock,
                                           on_check=PlanCheckQueue(self.queue).enqueue)
        self.projects = FirestoreProjectStore(self.kit.db, PROJECTS)
        env = SimpleNamespace(domain_users_collection="users", is_production=False)
        self.users = FirestoreUserRepository(self.kit.db, env, FirestoreAccountRepository(self.kit.db, "accounts"))
        self.rig = CheckerRig()
        self.skills = Skills(toy_planning="Toy text the plan was made by.")
        self.built: List[str] = []
        self.task = self.task_over(REGISTRY)

    def task_over(self, registry: Any) -> PlanCheckTask:
        async def build(user_id: str, read_answer: Any, response_schema: Any) -> Any:
            self.built.append(user_id)
            return self.rig.agent(user_id, read_answer, response_schema)

        factory = SimpleNamespace(build_coaching_plan_checker_agent=build)
        return PlanCheckTask(self.users, self.projects, self.store, registry,
                             EngineReader(self.store, registry, {toy.PACKAGE: self.services}),
                             build_plan_checker(factory, self.skills), clock=self.clock)

    async def programme(self, slug: str = SLUG, setting: ProjectExecutionSetting = CLAUDE) -> None:
        if await self.users.get_user(USER) is None:
            await self.users.create_user(UserProfile(user_id=USER, email="toy@example.com", display_name="Toy",
                                                     account_id=ACCOUNT, config=UserBotConfig(timezone=ZONE)))
        await self.projects.create_project(Project(
            user_id=USER, slug=slug, template=toy.PACKAGE, created_at=MORNING, bound_channel=None,
            provenance_key="toy-key-one", execution=setting))
        await self.root()

    def record(self) -> Any:
        return self.kit.db.collection(PROJECTS).document(f"{USER}:{SLUG}")

    def script(self, *answers: Any, provider: str = FIRST) -> None:
        self.rig.llms[provider].script = list(answers)

    def requests(self, provider: str = FIRST) -> List[Any]:
        return self.rig.llms[provider].requests

    async def deliver(self, call: int = -1, retries: Optional[int] = None,
                      task: Optional[PlanCheckTask] = None) -> Tuple[Dict[str, Any], int]:
        """The queue's delivery of its `call`-th task, `retries` failed ones before it."""
        headers = {} if retries is None else {"X-CloudTasks-TaskName": "toy-task",
                                              "X-CloudTasks-TaskRetryCount": str(retries)}
        return await (task or self.task)(self.queue.calls[call]["payload"], headers)

    async def fail(self) -> None:
        """The last task's every delivery fails at its provider: the first at one, the redeliveries at the other."""
        self.rig = CheckerRig()         # a later hour: the provider's breaker has closed since the last round
        self.script(LLMServerError("toy provider down"))
        self.script(*[LLMServerError("toy provider down")] * (MAX_CHECK_DELIVERIES - 1), provider=LATER)
        for retries in range(MAX_CHECK_DELIVERIES):
            body, status = await self.deliver(retries=retries)
            assert status == (503 if retries + 1 < MAX_CHECK_DELIVERIES else 200), body
        assert (len(self.requests()), len(self.requests(LATER))) == (1, MAX_CHECK_DELIVERIES - 1)

    def checks(self) -> List[Dict[str, Any]]:
        """The `plan_check` records as stored, oldest first."""
        return sorted((v for v in self.values().values() if v["attribute"] == "plan_check"), key=lambda v: v["at"])

    def statuses(self) -> List[str]:
        return [c["fields"]["status"] for c in self.checks()]

    async def summary(self, days: int = 0) -> str:
        reader = ProgrammeReader(self.store, REGISTRY, {toy.PACKAGE: self.services})
        inp = await reader.read(USER, SLUG, toy.PACKAGE, DAY + timedelta(days=days), DAY)
        return render_summary(inp, RunKind.CHAT).text


@pytest.fixture
async def world(kit_db):
    w = CheckWorld(kit_db)
    await w.programme()
    return w


def bind(plan: str, **fields: Any) -> Dict[str, Any]:
    return item("set", attribute="programme_plan", value=plan, **fields)


def reply(finding: str, status: str) -> Dict[str, Any]:
    return item("set", attribute="finding", key=finding, value=status)


RETRY = item("set", attribute="plan_check", fields={"status": "retry"})


# ----------------------------------------------------------------------------- from a saved plan to a plan in force


async def test_a_saved_plan_is_checked_revised_and_comes_into_force(world):
    saved = await world.write("plan", programme_item())
    assert not saved.failed
    [task] = world.queue.calls
    [pending] = world.checks()
    assert (task["task_type"], task["deadline_seconds"]) == ("coaching_plan_check", CHECK_DEADLINE_S)
    assert task["payload"] == {"user_id": USER, "slug": SLUG, "check": pending["id"]}
    assert task["dedup_key"] == f"coaching_plan_check:{USER}:{SLUG}:{pending['id']}"

    second = {**FINDING, "part": "the prose", "text": "Toy prose promises a drill no unit holds."}
    world.script(answer(FINDING, second))
    assert await world.deliver() == ({"findings": 2}, 200)
    findings = world.raw(FINDINGS)
    first = findings["find-1"]
    assert {k: first[k] for k in ("plan", "version", "milestone", "part", "criterion", "text", "by", "actor")} == {
        "plan": "plan-1", "version": 1, "milestone": "first_plan", "by": "engine", "actor": "code", **FINDING}
    done = world.checks()[-1]
    assert done["fields"] == {"status": "findings_in", "plan": "plan-1", "version": 1, "milestone": "first_plan"}
    assert (done["by"], done["actor"]) == ("engine", "code")
    assert pending["at"] < first["at"] < findings["find-2"]["at"] < done["at"]

    held = await world.write("plan_check", bind("plan-1"), run=world.run("t-2"))
    assert texts.i7_unanswered(("find-1", "find-2")) in held.text
    answered = await world.write("plan_check", reply("find-1", "accepted"), reply("find-2", "rejected"),
                                 run=world.run("t-3"))
    assert not answered.failed, answered.text
    revised = await world.write("plan", programme_item(derived_from="plan-1", cites=["find-1"], in_force=True,
                                                       text="toy second version"), run=world.run("t-4"))
    assert not revised.failed, revised.text
    assert (await world.current("programme_plan")).fields == {"plan": "plan-2", "version": 2}
    assert len(world.queue.calls) == 1              # the revision is no milestone version: one check a milestone


async def test_a_plan_without_a_finding_comes_into_force_as_it_is(world):
    await world.write("plan", programme_item())
    world.script(answer())
    assert await world.deliver() == ({"findings": 0}, 200)
    bound = await world.write("plan", bind("plan-1"), run=world.run("t-2"))
    assert not bound.failed and (await world.current("programme_plan")).fields["plan"] == "plan-1"


# ----------------------------------------------------------------------------- whether a delivery runs


async def test_a_redelivery_after_the_result_calls_no_model_and_writes_nothing(world):
    await world.write("plan", programme_item())
    world.script(answer(FINDING))
    await world.deliver()
    before = world.values()
    assert await world.deliver(retries=1) == ({"skipped": "not_due"}, 200)
    assert world.values() == before and world.rig.calls() == [FIRST] and list(world.raw(FINDINGS)) == ["find-1"]


async def test_of_two_deliveries_at_once_one_result_is_written(world, monkeypatch):
    """Both found the check due and both asked the model; their commits meet, and the second one's result is dropped."""
    await world.write("plan", programme_item())
    generate, both = world.rig.llms[FIRST].generate_content, asyncio.Barrier(2)

    async def together(request):
        await asyncio.wait_for(both.wait(), 5)
        return await generate(request)

    monkeypatch.setattr(world.rig.llms[FIRST], "generate_content", together)
    world.script(answer(FINDING), answer(FINDING))
    answers = await asyncio.gather(world.deliver(), world.deliver())
    assert len(world.requests()) == 2
    assert sorted(answers, key=str) == [({"findings": 1}, 200), ({"skipped": "not_due"}, 200)]
    assert list(world.raw(FINDINGS)) == ["find-1"] and world.statuses() == ["pending", "findings_in"]


async def test_a_task_of_an_older_version_runs_nothing_once_a_newer_check_took_its_place(world):
    await _bound_first(world)
    await _new_setting_plan(world, "toy:park", "t-3")
    await _new_setting_plan(world, "toy:home", "t-4")
    old, new = world.queue.calls[-2:]
    assert old["payload"]["check"] != new["payload"]["check"]
    world.script(answer())
    assert await world.deliver(call=-2) == ({"skipped": "not_due"}, 200)
    assert world.requests() == []
    assert await world.deliver() == ({"findings": 0}, 200)
    assert world.checks()[-1]["fields"]["plan"] == "plan-3"


async def test_a_result_that_comes_after_a_newer_versions_check_opened_is_dropped(world, monkeypatch):
    """The coach saves a newer milestone version while the checker reads the old one: its late findings land nowhere."""
    await _bound_first(world)
    await _new_setting_plan(world, "toy:park", "t-3")
    old = len(world.queue.calls) - 1
    generate = world.rig.llms[FIRST].generate_content

    async def slow(request):
        await _new_setting_plan(world, "toy:home", "t-4")
        return await generate(request)

    monkeypatch.setattr(world.rig.llms[FIRST], "generate_content", slow)
    world.script(answer(FINDING))
    assert await world.deliver(call=old) == ({"skipped": "not_due"}, 200)
    assert world.raw(FINDINGS) == {}
    assert world.checks()[-1]["fields"] == {"status": "pending", "plan": "plan-3", "version": 3,
                                            "milestone": "setting_change"}


@pytest.fixture(autouse=True)
def _settings_are_milestones(monkeypatch):
    """The toy with the kernel's `setting_change` on (it turns it off), a type milestone on its unit plans that each
    test turns on by its flag, and a skill for the step that makes a programme plan."""
    _toy_steps(monkeypatch, milestones_off=(), milestones=(),
               uses=toy.STEPS.uses + (StepUse("plan", "toy-planning", checklist=(
                   ChecklistItem(ChecklistKind.ATTRIBUTE, "toy:level"),)),))


async def _bound_first(world) -> None:
    """plan-1 checked with no finding and in force, then the clock a day on."""
    await world.write("plan", programme_item())
    world.script(answer())
    await world.deliver()
    assert not (await world.write("plan", bind("plan-1"), run=world.run("t-2"))).failed
    world.rig.llms[FIRST].requests.clear()
    world.clock.day(1)


async def _new_setting_plan(world, setting: str, turn: str) -> None:
    """The setting changed and a new programme plan saved at that milestone, on day 1."""
    moved = await world.write("review", item("set", why="correction: toy setting",
                                               attribute="setting", value=setting), run=world.run(turn, days=1))
    assert not moved.failed, moved.text
    saved = await world.write("plan", programme_item(text=f"toy plan at {setting}"), run=world.run(turn, days=1))
    assert not saved.failed and world.checks()[-1]["fields"]["milestone"] == "setting_change", saved.text


async def test_the_check_of_another_frames_first_plan_does_not_stop_the_older_one(world):
    await world.write("plan", programme_item(FRAME_A))
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    world.script(answer(), answer(FINDING))
    assert await world.deliver(call=1) == ({"findings": 0}, 200)
    assert await world.deliver(call=0) == ({"findings": 1}, 200)
    assert world.raw(FINDINGS)["find-1"]["plan"] == "plan-1"


@pytest.mark.parametrize("reason, make", [
    ("user_inactive", lambda w: w.kit.db.collection("users").document(USER).update({"is_active": False})),
    ("user_inactive", lambda w: w.kit.db.collection("users").document(USER).delete()),
    ("not_an_open_programme", lambda w: w.record().update({"template": "no-such-type"})),
    ("not_an_open_programme", lambda w: w.record().update({"archived": ProjectArchive(
        outcome="closed", archived_at=MORNING).model_dump(mode="json")})),
])
async def test_a_locked_user_or_a_closed_programme_costs_no_call(world, reason, make):
    await world.write("plan", programme_item())
    await make(world)
    assert await world.deliver() == ({"skipped": reason}, 200)
    assert world.built == [] and world.statuses() == ["pending"]


async def test_a_project_without_a_programme_costs_no_call(kit_db):
    world = CheckWorld(kit_db)
    await world.programme(slug="toy-other")
    assert await world.task({"user_id": USER, "slug": "toy-other", "check": "val-1"}, {}) == (
        {"skipped": "no_programme"}, 200)
    assert await world.task({"user_id": USER, "slug": "toy-gone", "check": "val-1"}, {}) == (
        {"skipped": "not_an_open_programme"}, 200)


async def test_with_no_registered_type_nothing_is_read_and_no_call_is_made(world, monkeypatch):
    """The dark path: before the switch no type is registered."""
    await world.write("plan", programme_item())

    async def no_read(user_id):
        raise AssertionError("a dark task reads nothing")

    monkeypatch.setattr(world.users, "get_user", no_read)
    assert await world.deliver(task=world.task_over(EMPTY)) == ({"skipped": "no_coaching_type"}, 200)
    assert world.built == [] and world.statuses() == ["pending"]


async def test_a_payload_without_its_check_is_refused(world):
    assert await world.task({"user_id": USER, "slug": SLUG}, {}) == ({"error": "malformed payload"}, 400)


# ----------------------------------------------------------------------------- the project's own setting


async def test_two_projects_with_different_settings_are_each_checked_on_their_own(world):
    other = "toy-other"
    await world.programme(slug=other, setting=GROK)
    await world.store.create_root(USER, other, await world.store.read_root(USER, SLUG))
    await world.write("plan", programme_item())
    await world.write("plan", programme_item(), run=replace(world.run(), slug=other))
    world.script(*[LLMServerError("toy provider down")] * 2)
    assert [(await world.deliver(call=n, retries=0))[1] for n in (0, 1)] == [503, 503]
    assert [(r.model_name, r.thinking) for r in world.requests()] == [("openai-performance", "high")] * 2
    assert world.requests("claude") == world.requests("grok") == []
    world.script(answer(), provider="claude")
    world.script(answer(), provider="grok")
    assert [(await world.deliver(call=n, retries=1))[1] for n in (0, 1)] == [200, 200]
    assert len(world.requests()) == 2
    assert [(r.model_name, r.thinking) for r in world.requests("claude")] == [("claude-performance", "high")]
    assert [(r.model_name, r.thinking) for r in world.requests("grok")] == [("grok-balanced", "low")]


async def test_the_setting_is_read_when_the_check_runs_so_a_change_reaches_the_queued_one(world):
    await world.write("plan", programme_item())
    world.script(LLMServerError("toy provider down"))
    assert await world.deliver(retries=0) == ({"error": "check_failed"}, 503)
    await world.record().update({"execution": GROK.model_dump(mode="json")})
    world.script(answer(), provider="grok")
    assert await world.deliver(retries=1) == ({"findings": 0}, 200)
    assert len(world.requests()) == 1 and world.requests("claude") == []
    assert world.requests("grok")[0].model_name == "grok-balanced"


@pytest.mark.parametrize("retries, runs_on", [(None, BACKGROUND_EXECUTION), (1, CLAUDE)])
async def test_a_check_is_billed_to_its_owners_account(world, retries, runs_on):
    await world.write("plan", programme_item())
    billed = []

    async def run_checker(user_id, account_id, slug, setting, text, project_type):
        billed.append((user_id, account_id, slug, setting))
        return ()

    task = world.task_over(REGISTRY)
    task._checker = replace(task._checker, run_checker=run_checker)
    assert await world.deliver(task=task, retries=retries) == ({"findings": 0}, 200)
    assert billed == [(USER, ACCOUNT, SLUG, runs_on)]


@pytest.mark.parametrize("setting", [CLAUDE, BACKGROUND_EXECUTION])
async def test_the_first_delivery_runs_on_the_background_setting_and_a_redelivery_on_the_projects(world, setting):
    await world.record().update({"execution": setting.model_dump(mode="json")})
    await world.write("plan", programme_item())
    sent = []

    async def run_checker(user_id, account_id, slug, setting, text, project_type):
        sent.append(setting)
        if len(sent) == 1:
            raise RuntimeError("toy crash")
        return ()

    task = world.task_over(REGISTRY)
    task._checker = replace(task._checker, run_checker=run_checker)
    assert await world.deliver(task=task, retries=0) == ({"error": "check_failed"}, 503)
    assert await world.deliver(task=task, retries=1) == ({"findings": 0}, 200)
    assert sent == [BACKGROUND_EXECUTION, setting]


def test_the_queue_waits_longer_than_a_check_may_take_and_no_longer_than_it_can():
    """A deadline under the agent's own timeout would redeliver, and pay for, a check that is still running."""
    assert COACHING_PLAN_CHECKER.timeout_ms / 1000 < CHECK_DEADLINE_S <= 1800


# ----------------------------------------------------------------------------- failures and the coach's retry


@pytest.mark.parametrize("script, prompt", [
    ([LLMServerError("toy provider down")], None), ([], CheckerPrompt(fail=True))])
async def test_a_failed_check_asks_for_another_delivery_and_a_later_one_gives_the_result(world, script, prompt):
    await world.write("plan", programme_item())
    whole = world.rig.prompt
    world.rig.prompt = prompt or whole
    world.script(*script)
    assert await world.deliver(retries=0) == ({"error": "check_failed"}, 503)
    assert world.statuses() == ["pending"]
    world.rig.prompt = whole
    world.script(answer(), provider=LATER)
    assert await world.deliver(retries=1) == ({"findings": 0}, 200)


async def test_a_step_skill_that_cannot_be_read_fails_the_check_and_no_call_is_made(world, caplog):
    await world.write("plan", programme_item())
    world.skills.bodies.clear()
    with caplog.at_level(logging.ERROR):
        assert await world.deliver() == ({"error": "check_failed"}, 503)
    assert "no skill toy-planning" in caplog.text and world.rig.calls() == []


async def test_the_last_delivery_writes_failed_the_summary_says_so_and_a_retry_brings_the_result(world):
    await world.write("plan", programme_item())
    await world.fail()
    failed = world.checks()[-1]
    assert failed["fields"] == {"status": "failed", "plan": "plan-1", "version": 1, "milestone": "first_plan",
                                "failures": MAX_CHECK_DELIVERIES}
    assert (failed["by"], failed["actor"]) == ("engine", "code") and world.raw(FINDINGS) == {}
    assert "plan check failed ×3: plan-1 version 1" in await world.summary()
    assert await world.deliver(retries=0) == ({"skipped": "not_due"}, 200)      # nothing repeats on its own
    held = await world.write("plan", bind("plan-1"), run=world.run("t-2"))
    assert texts.i7_failed("plan-1", 1, 3, "plan-1") in held.text

    again = await world.write("plan_check", RETRY, run=world.run("t-3"))
    assert not again.failed and "is queued again" in again.text, again.text
    assert world.queue.calls[-1]["payload"]["check"] == world.checks()[-1]["id"]
    assert world.checks()[-1]["fields"]["failures"] == 3 and "failed ×" not in await world.summary()
    assert (await world.write("plan_check", RETRY, run=world.run("t-4"))).failed    # one under way is not queued twice
    await world.fail()
    assert world.checks()[-1]["fields"]["failures"] == 6                        # counted over every round
    await world.write("plan_check", RETRY, run=world.run("t-5"))
    world.rig = CheckerRig()
    world.script(answer())
    assert await world.deliver() == ({"findings": 0}, 200)
    assert world.checks()[-1]["fields"] == {"status": "findings_in", "plan": "plan-1", "version": 1,
                                            "milestone": "first_plan"}
    assert not (await world.write("plan", bind("plan-1"), run=world.run("t-6"))).failed


async def test_a_check_the_queue_lost_is_named_from_the_next_day_and_can_be_asked_for_again(world, caplog):
    world.queue.fail = True
    with caplog.at_level(logging.ERROR):
        saved = await world.write("plan", programme_item())
    assert not saved.failed and "is not queued" in caplog.text                  # the write stands
    world.queue.fail = False
    refused = await world.write("plan_check", RETRY, run=world.run("t-2"))
    assert refused.failed and texts.CHECK_NOT_FAILED in refused.text
    assert "plan check without a result" not in await world.summary()
    assert "plan check without a result: the check of plan-1 version 1" in await world.summary(days=1)
    world.clock.day(1)
    assert not (await world.write("plan_check", RETRY, run=world.run("t-3", days=1))).failed
    world.script(answer())
    assert await world.deliver() == ({"findings": 0}, 200)


async def test_a_retry_that_meets_a_result_written_meanwhile_reads_again_and_queues_nothing(world, monkeypatch):
    await world.write("plan", programme_item())
    await world.fail()
    commit, landed = world.store.commit, []

    async def raced(user, slug, names, apply):
        if not landed:
            landed.append(value("val-50", "plan_check", {"status": "findings_in", "plan": "plan-1", "version": 1,
                                                         "milestone": "first_plan"}, minute=300, by="engine"))
            await commit(user, slug, CommitNames(), lambda reads: CommitWrites(records=tuple(landed)))
        return await commit(user, slug, names, apply)

    monkeypatch.setattr(world.store, "commit", raced)
    refused = await world.write("plan_check", RETRY, run=world.run("t-2"))
    assert refused.failed and texts.CHECK_NOT_FAILED in refused.text and len(world.queue.calls) == 1


@pytest.mark.parametrize("over", [{"fields": {"status": "answered"}}, {"key": "plan-1"},
                                  {"fields": {"status": "retry", "plan": "plan-1"}}])
async def test_the_coach_writes_plan_check_in_no_other_form(world, over):
    await world.write("plan", programme_item())
    await world.fail()
    before = world.values()
    refused = await world.write("plan_check", {**RETRY, **over}, run=world.run("t-2"))
    assert refused.failed and texts.CHECK_RETRY_ONLY in refused.text and world.values() == before


async def test_a_store_that_fails_asks_for_another_delivery_and_counts_no_failure(world, monkeypatch):
    await world.write("plan", programme_item())
    world.script(answer(), answer(), provider=LATER)
    commit = world.store.commit

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "commit", down)
    assert await world.deliver(retries=2) == ({"error": "store_failed"}, 500)
    monkeypatch.setattr(world.store, "commit", commit)
    assert world.statuses() == ["pending"]
    assert await world.deliver(retries=3) == ({"findings": 0}, 200)


# ----------------------------------------------------------------------------- the commit


async def test_a_plan_bound_while_the_result_is_written_is_read_again_and_the_model_is_not(world, monkeypatch):
    await world.write("plan", programme_item())
    commit, seen = world.store.commit, []

    async def raced(user, slug, names, apply):
        if not seen:
            seen.append(value("val-50", "unit_plan", {"plan": "plan-9", "version": 1}, minute=90, by="unit_plan"))
            await commit(user, slug, CommitNames(), lambda reads: CommitWrites(records=tuple(seen)))
        return await commit(user, slug, names, apply)

    monkeypatch.setattr(world.store, "commit", raced)      # another write lands between the read and the commit
    world.script(answer(FINDING))
    assert await world.deliver() == ({"findings": 1}, 200)
    assert len(world.requests()) == 1 and list(world.raw(FINDINGS)) == ["find-1"]


async def test_a_programme_that_keeps_changing_asks_for_another_delivery(world, monkeypatch):
    await world.write("plan", programme_item())
    commit, landed = world.store.commit, []

    async def raced(user, slug, names, apply):
        n = len(landed)
        landed.append(n)
        other = value(f"val-{50 + n}", "unit_plan", {"plan": "plan-9", "version": 1}, minute=90 + n, by="unit_plan")
        await commit(user, slug, CommitNames(), lambda reads: CommitWrites(records=(other,)))
        return await commit(user, slug, names, apply)

    monkeypatch.setattr(world.store, "commit", raced)
    world.script(answer(FINDING))
    assert await world.deliver() == ({"error": "stale"}, 503)
    assert world.raw(FINDINGS) == {} and world.statuses() == ["pending"]


async def test_a_result_is_never_dated_before_the_check_it_answers(world):
    """A client who moved west: the task's day is behind the day the plan was saved on."""
    await world.write("plan", programme_item(), run=world.run(days=1))
    [pending] = world.checks()
    world.script(answer(FINDING))
    await world.deliver()
    done, found = world.checks()[-1], world.raw(FINDINGS)["find-1"]
    assert pending["on"] == found["on"] == done["on"] == (DAY + timedelta(days=1)).isoformat()
    assert pending["at"] < found["at"] < done["at"] and world.statuses() == ["pending", "findings_in"]


async def test_a_result_before_the_night_cutoff_belongs_to_the_client_day_that_is_ending(world):
    await world.write("plan", programme_item())
    world.task._clock = lambda: MORNING + timedelta(hours=17)       # 02:00 in Berlin, the day after DAY
    world.script(answer())
    await world.deliver()
    assert world.checks()[-1]["on"] == DAY.isoformat()


# ----------------------------------------------------------------------------- a unit plan at its own milestone


async def _unit_check_failed(world, monkeypatch) -> None:
    """The programme plan in force; a unit plan saved at the type's milestone, whose check failed."""
    await _bound_first(world)
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan",
                                                  checker_input=("toy:level", "toy:skill_label", "frame")),))
    saved = await world.write("unit_plan", item("plan", **UNIT_PLAN), run=world.run("t-3", days=1))
    assert await world.current("unit_plan") is None, saved.text
    await world.fail()


async def _unchecked(world) -> Any:
    answered = await world.write("unit_plan", item("plan", derived_from="plan-2", text="toy unit again", **UNIT_PLAN),
                                 run=world.run("t-4", days=1))
    assert not answered.failed and "marked unchecked" in answered.text, answered.text
    return await world.current("unit_plan")


async def test_a_unit_plan_goes_on_unchecked_after_a_failure_and_a_clean_result_ends_the_mark(world, monkeypatch):
    await _unit_check_failed(world, monkeypatch)
    marked = await _unchecked(world)
    assert marked.fields == {"plan": "plan-3", "version": 2, "unchecked": True}
    assert "unit_plan plan-3 v2 unchecked" in await world.summary(days=1)
    await world.write("plan_check", RETRY, run=world.run("t-5", days=1))
    world.script(answer())
    assert await world.deliver() == ({"findings": 0}, 200)
    ended = await world.current("unit_plan")
    assert ended.fields == {"plan": "plan-3", "version": 2} and ended.envelope.by == "engine"
    assert ended.envelope.at > marked.envelope.at


async def test_the_mark_ends_with_the_last_answer_when_no_finding_is_accepted(world, monkeypatch):
    await _unit_check_failed(world, monkeypatch)
    await _unchecked(world)
    await world.write("plan_check", RETRY, run=world.run("t-5", days=1))
    world.script(answer(FINDING, {**FINDING, "part": "line 2"}))
    await world.deliver()
    assert (await world.current("unit_plan")).fields["unchecked"] is True
    first = await world.write("plan_check", reply("find-1", "rejected"), run=world.run("t-6", days=1))
    assert texts.UNCHECKED_ENDED not in first.text
    last = await world.write("plan_check", reply("find-2", "rejected"), run=world.run("t-7", days=1))
    assert texts.UNCHECKED_ENDED in last.text
    assert (await world.current("unit_plan")).fields == {"plan": "plan-3", "version": 2}


async def test_an_accepted_finding_keeps_the_mark_until_the_revision_that_cites_it(world, monkeypatch):
    await _unit_check_failed(world, monkeypatch)
    await _unchecked(world)
    await world.write("plan_check", RETRY, run=world.run("t-5", days=1))
    world.script(answer(FINDING))
    await world.deliver()
    accepted = await world.write("plan_check", reply("find-1", "accepted"), run=world.run("t-6", days=1))
    assert not accepted.failed and (await world.current("unit_plan")).fields["unchecked"] is True
    revised = await world.write("unit_plan", item("plan", why="correction: toy finding",
                                                  derived_from="plan-2", cites=["find-1"], text="toy unit mended", **UNIT_PLAN), run=world.run("t-7", days=1))
    assert not revised.failed, revised.text
    assert "unchecked" not in (await world.current("unit_plan")).fields


# ----------------------------------------------------------------------------- what the checker is given


async def test_the_checker_reads_the_plan_the_programmes_values_and_the_text_it_was_made_by(world, monkeypatch):
    await _bound_first(world)
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan",
                                                  checker_input=("toy:skill_label", "toy:level", "toy:kit")),))
    run = world.run("t-3", days=1)
    await world.write("intake", item("set", attribute="toy:skill_label", key="drill two", fields={"label": "new"}),
                      item("set", attribute="toy:skill_label", key="drill one", fields={"label": "steady"}),
                      item("add", attribute="toy:kit", fields={"item": "foam pad"}), run=run)
    await world.write("unit_plan", item("plan", **UNIT_PLAN), run=world.run("t-4", days=1))
    world.script(answer())
    assert await world.deliver() == ({"findings": 0}, 200)
    [given] = [m.parts[0].text for m in world.requests()[0].messages]
    assert "## the plan to check\nsaved at: toy:first_block" in given and "line 1: drill: toy stand" in given
    assert "## the programme plan it stands in\nplan-1" in given
    assert "the step unit_plan has no text of its own" in given
    assert given.index("toy:skill_label:drill one") < given.index("toy:skill_label:drill two")
    assert "foam pad" in given and "toy:level: no value in force" in given


async def test_the_unit_planned_under_a_first_plans_check_is_read_beside_it_with_the_text_it_was_made_by(world, monkeypatch):
    _toy_steps(monkeypatch, uses=tuple(u for u in toy.STEPS.uses if u.step != "unit_plan")
               + (StepUse("unit_plan", "toy-unit-planning"),))
    world.skills.bodies["toy_unit_planning"] = "Toy text the unit was made by."
    await world.write("plan", programme_item())
    planned = await world.write("unit_plan", item("plan", **UNIT_PLAN), run=world.run("t-2"))
    assert not planned.failed, planned.text
    world.script(answer())
    assert await world.deliver(0) == ({"findings": 0}, 200)
    given = world.requests()[0].messages[0].parts[0].text
    unit = given.split("## the unit that already runs under this check\n")[1].split("\n\n")[0]
    assert unit.startswith("plan-2 · unit_plan for") and "line 1: drill: toy stand" in unit
    assert "## the text that unit was made by\nToy text the unit was made by." in given
    assert "## the plan to check\nsaved at: first_plan\nplan-1 " in given


async def test_a_unit_that_does_not_run_under_the_check_is_not_shown_beside_the_plan(world):
    await _bound_first(world)
    await world.write("unit_plan", item("plan", **UNIT_PLAN), run=world.run("t-3", days=1))
    await world.write("goals", item("set", attribute="frame", value=FRAME_B), run=world.run("t-4", days=1))
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-5", days=1))
    world.script(answer())
    assert (await world.deliver())[1] == 200
    given = world.requests()[-1].messages[0].parts[0].text
    assert f"for {json.dumps(FRAME_B)}" in given or FRAME_B in given
    assert "the unit that already runs under this check" not in given


async def test_a_frames_first_plan_waits_for_the_first_unit_of_the_same_turn_and_a_retry_does_not(kit_db):
    waits = []

    class Waiting(RecordingDispatch):
        async def enqueue_worker_task(self, task_type, payload, delay_seconds=0, **rest):
            waits.append(delay_seconds)
            return await super().enqueue_worker_task(task_type, payload, **rest)

    world = CheckWorld(kit_db)
    world.queue = Waiting()
    world.writes = CoachingWriteService(world.store, REGISTRY, world.dispatch.dispatch, clock=world.clock,
                                        on_check=PlanCheckQueue(world.queue).enqueue)
    await world.programme()
    await world.write("plan", programme_item())
    await world.fail()
    again = await world.write("plan_check", RETRY, run=world.run("t-2"))
    assert not again.failed, again.text
    assert waits == [FIRST_UNIT_WAIT_S, 0]


async def test_a_unit_plan_of_a_frame_without_a_plan_in_force_is_read_beside_that_frames_newest(world, monkeypatch):
    await _bound_first(world)
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan"),),
               milestones_off=("first_plan",))
    run = world.run("t-3", days=1)
    await world.write("goals", item("set", attribute="frame", value=FRAME_B), run=run)
    await world.write("plan", programme_item(FRAME_B), run=run)
    newest = await world.write("plan", programme_item(FRAME_B, why="correction: toy order", text="toy newest"), run=run)
    assert not newest.failed, newest.text
    await world.write("unit_plan", item("plan", **UNIT_PLAN), run=world.run("t-4", days=1))
    world.script(answer())
    assert (await world.deliver())[1] == 200
    assert "## the programme plan it stands in\nplan-3" in world.requests()[0].messages[0].parts[0].text


async def test_a_plan_made_on_the_kernels_common_text_is_checked_and_no_skill_is_looked_for(world, monkeypatch):
    _toy_steps(monkeypatch, uses=toy.STEPS.uses + (StepUse("plan", COMMON_TEXT),))
    await world.write("plan", programme_item())
    world.script(answer())
    assert await world.deliver() == ({"findings": 0}, 200)
    assert "the step plan has no text of its own" in world.requests()[0].messages[0].parts[0].text


async def test_a_programme_plan_is_read_with_its_own_frames_content_and_its_steps_skill(world, monkeypatch):
    entry = REGISTRY.entry(toy.PACKAGE)
    pack = PackSpec(part_for=lambda frame, facts, parts: {"content of": frame})
    monkeypatch.setitem(REGISTRY._entries, toy.PACKAGE,
                        replace(entry, descriptor=replace(entry.descriptor, pack=pack)))
    await world.write("plan", programme_item(FRAME_A))
    world.script(answer())
    await world.deliver()
    given = world.requests()[0].messages[0].parts[0].text
    assert json.dumps({"content of": FRAME_A}) in given
    assert "## the text it was made by\nToy text the plan was made by." in given
    assert "## the programme plan it stands in" not in given


async def test_the_content_comes_from_the_programmes_own_copy_and_only_its_chosen_parts_are_read(world, monkeypatch):
    entry = REGISTRY.entry(toy.PACKAGE)

    def shipped(version):
        parts = {f"drills-{side}": ({"id": f"{side} {version}"},) for side in ("left", "right")}
        pack = PackSpec(select=lambda facts: "toy", copy=lambda code: PackContent(version, parts), copy_points=("frame",),
                        parts=("drills-<side>",), part_reads=lambda frame, facts, held: held[1:],
                        part_for=lambda frame, facts, parts: {"for": frame, **parts})
        monkeypatch.setitem(REGISTRY._entries, toy.PACKAGE,
                            replace(entry, descriptor=replace(entry.descriptor, pack=pack)))

    shipped(1)
    await world.write("plan", programme_item(FRAME_A))
    shipped(2)                          # a newer pack ships while the frame runs on its copy
    world.script(answer())
    await world.deliver()
    given = world.requests()[0].messages[0].parts[0].text
    assert json.dumps({"for": FRAME_A, "drills-right": [{"id": "right 1"}]}) in given


async def test_at_the_plateaus_option_the_checker_reads_the_log_of_checks_and_the_last_replan(world):
    await _bound_first(world)
    run = world.run("t-3", days=1)
    for n, progress in enumerate(("no_gain", "gained")):
        await world.kit.append(value(f"val-{60 + n}", "check_progress", {"value": progress}, minute=n, by="check"))
    replanned = await world.write("plateau", item("set", attribute="last_replan", fields={"option": "toy option"}),
                                  run=run)
    assert not replanned.failed, replanned.text
    await world.write("plan", programme_item(text="toy plan after the plateau"), run=run)
    assert world.checks()[-1]["fields"]["milestone"] == "plateau_option"
    world.script(answer())
    assert (await world.deliver())[1] == 200
    block = world.requests()[0].messages[0].parts[0].text.split("## the checks so far and the last re-plan\n")[1]
    assert block.index("no_gain") < block.index("gained") < block.index("toy option")


async def test_the_task_reads_the_clock_of_the_service_it_runs_in(world):
    """Production gives no clock: the result is dated by the real one, never before the check it answers."""
    await world.write("plan", programme_item())
    world.task._clock = PlanCheckTask(*[None] * 6)._clock      # type: ignore[arg-type]
    world.script(answer())
    assert await world.deliver() == ({"findings": 0}, 200)
    [pending, done] = world.checks()
    assert pending["at"] < done["at"]
