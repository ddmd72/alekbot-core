"""The `coaching_plan_check` `/worker` task (COACHING_PLATFORM_RFC §5.3.6, §9; kernel concept §3.5): one plan check run.
The `/worker` blueprint refuses an inactive user for a payload that names one; the task reads the user fresh too.

1. **Whether it runs.** Nothing (200) while no coaching type is registered, for a locked user, a project that is no
   longer an open coaching programme, a programme with no root, and a status record that is not due
   (`check_run.due`: a redelivery after the result, an old task beside a retry, a check a newer one took the place
   of). All of it is read before the model is called, so none of these costs anything.
2. **The input** (`checker_input.py`), read now: the checked plan, the facts of the client day (`EngineReader`), the
   programme plan beside a unit plan, or beside a programme plan the unit's that runs under this check, the values of
   every milestone's input, the text each plan was made by (`read_text`, the step's skill; none for a step on the
   kernel's common text), the log of the checks at the plateau,
   the parts of the programme's own pack copy the type's content comes from (`pack_reads.py`).
3. **The call** (`run_checker`, composition's) goes on what the type's policy answers for a plan check (`policy_of`,
   `decisions/project_type_policy.md`): the project's execution setting as stored now, unless the type names another for
   the first delivery. So a changed setting changes the next check.
4. **The result**: findings, then `findings_in`, in one transaction whose reads are compared with the log the rules
   ran over; a plan check or a unit plan in force that changed meanwhile is read again and the rule is asked again
   (`STALE_ATTEMPTS`), never the model. A result that is no longer due is dropped: a late result of an older version
   never replaces the current check. The type's own mirrors follow at the programme's next run (`settle` replays them).
   Findings written ask for the plan run that answers them (`on_findings`, §5.4.8), a check without one included: the
   plan is still to be brought into force.
5. **A failure** (the input not read, no prompt, the provider, an answer that cannot be read) answers 503 and the
   queue delivers again; the `MAX_CHECK_DELIVERIES`-th writes `failed` with the count and answers 200. From there the
   summary's failed line and the coach's `status=retry` go on. A store that cannot be read or written before or after
   the check answers 500: no failure of the checker, so nothing is counted.

Public interface:
    MAX_CHECK_DELIVERIES, STALE_ATTEMPTS, CheckerUnavailable
    RunChecker(user_id, account_id, slug, setting, text, project_type) -> tuple of CheckFinding       raises for no answer
    ReadText(user_id, skill) -> str                                                     raises for no such text
    PlanChecker(run_checker, read_text)
    PlanCheckTask(users, projects, store, registry, reader, checker, clock, on_findings, policy_of)
    __call__(payload, headers) -> (answer, status)
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple

from ...domain.cloud_task_delivery import CloudTaskDelivery
from ...domain.coaching.check_run import CheckFinding, Stamps, due, failed_writes, result_writes, status_of
from ...domain.coaching.checker_input import CheckerFacts, input_attributes, plan_step, render_checker_input
from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.extension.vocabulary import KeyKind
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY
from ...domain.coaching.names import (CHECK_PROGRESS, COMMON_TEXT, FRAME, PLAN_CHECK_ATTR, PROGRAMME_PLAN,
                                      UNDER_CHECK, UNIT_PLAN_ATTR, RecordKind)
from ...domain.coaching.plan_check import PLATEAU_OPTION, CheckLog, frame_in_force, held_milestones, programme_of
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import PlanRecord, ProgrammeRoot, ValueRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.store_calls import CommitNames, CommitReads, CommitWrites
from ...domain.project import Project, ProjectExecutionSetting
from ...domain.project_policy import BackgroundWork, PolicyOf, default_policy
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger
from .check_log_read import oldest_first, read_check_log
from .engine_reader import EngineReader
from .pack_reads import read_copy_parts

# Deliveries that may each pay for a check; the last one writes `failed` instead of asking for another (the fold's
# number, `project_fold_task_keys.MAX_FOLD_DELIVERIES`).
MAX_CHECK_DELIVERIES = 3
STALE_ATTEMPTS = 3
Answer = Tuple[Dict[str, Any], int]
RunChecker = Callable[[str, str, str, ProjectExecutionSetting, str, str], Awaitable[Tuple[CheckFinding, ...]]]
ReadText = Callable[[str, str], Awaitable[str]]
OnFindings = Callable[[str, str, str], Awaitable[Any]]                # (user, slug, the check's status record)


@dataclass(frozen=True)
class PlanChecker:
    """The task's calls out of the kernel, built by composition: the checker, and the text a plan was made by."""

    run_checker: RunChecker
    read_text: ReadText


_DOCS = (DocName(PLAN_CHECK_ATTR), DocName(UNIT_PLAN_ATTR))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CheckerUnavailable(Exception):
    """The checker gave no answer: its failure's code and detail, never the plan's words."""


@dataclass(frozen=True)
class _Check:
    """One check to run: whose it is, the programme, and the log it was found due in."""

    user_id: str
    account_id: str
    slug: str
    record: str                 # the status record the task was queued for
    zone: str
    project: Project
    descriptor: TypeDescriptor
    cutoff: int
    root: ProgrammeRoot
    log: CheckLog
    check_id: Optional[str]
    pending: ValueRecord

    @property
    def who(self) -> str:
        return f"{self.user_id[:8]}:{self.slug}:{self.record}"

    @property
    def plan(self) -> PlanRecord:
        return self.log.plans[str(self.pending.fields.get("plan"))]


class PlanCheckTask:
    def __init__(self, users: UserRepository, projects: ProjectStorePort, store: CoachingStorePort,
                 registry: CoachingRegistry, reader: EngineReader, checker: PlanChecker,
                 clock: Callable[[], datetime] = _utc_now, on_findings: Optional[OnFindings] = None,
                 policy_of: PolicyOf = default_policy) -> None:
        self._users = users
        self._projects = projects
        self._store = store
        self._registry = registry
        self._reader = reader
        self._checker = checker
        self._clock = clock
        self._on_findings = on_findings
        self._policy_of = policy_of

    async def __call__(self, payload: Dict[str, Any], headers: Mapping[str, Any]) -> Answer:
        try:
            user_id, slug, record = str(payload["user_id"]), str(payload["slug"]), str(payload["check"])
        except KeyError as e:
            logger.error("[CoachingPlanCheck] malformed payload: no %s", e)
            return {"error": "malformed payload"}, 400
        if not self._registry.descriptors():
            return {"skipped": "no_coaching_type"}, 200
        delivery = CloudTaskDelivery.from_headers({str(k): str(v) for k, v in headers.items()})
        retries = delivery.retry_count if delivery is not None and delivery.retry_count is not None else 0
        try:
            check = await self._due(user_id, slug, record)
            if isinstance(check, str):
                logger.info("[CoachingPlanCheck] %s:%s:%s nothing done (%s)", user_id[:8], slug, record, check)
                return {"skipped": check}, 200
            try:
                found = await self._found(check, retries == 0)
            except Exception as e:
                return await self._failed(check, retries + 1, e)
            answer, status = await self._written(check, lambda reads, c, stamps: result_writes(
                reads, c.log, status_of(c.log, c.pending), found, reads.doc(DocName(UNIT_PLAN_ATTR)).value(), stamps),
                {"findings": len(found)})
            if "findings" in answer and self._on_findings is not None:
                await self._on_findings(user_id, slug, f"check:{record}")
            return answer, status
        except Exception as e:          # the store: no failure of the checker, the queue delivers again
            logger.error("[CoachingPlanCheck] %s:%s:%s not run: %s: %s", user_id[:8], slug, record,
                         type(e).__name__, e, exc_info=True)
            return {"error": "store_failed"}, 500

    # ------------------------------------------------------------------------- whether it runs

    async def _due(self, user_id: str, slug: str, record: str) -> "_Check | str":
        user = await self._users.get_user(user_id)
        if user is None or not user.is_active:
            return "user_inactive"
        project = await self._projects.get_project(user_id, slug)
        if project is None or not self._registry.is_coaching(project.template) or project.archived is not None:
            return "not_an_open_programme"
        root = await self._store.read_root(user_id, slug)
        if root is None:
            return "no_programme"
        entry = self._registry.entry(project.template)
        log, check_id = await self._log(user_id, slug, entry.descriptor)
        pending = due(log, record)
        if pending is None:
            return "not_due"
        return _Check(user_id, user.account_id or "", slug, record, user.config.timezone, project, entry.descriptor,
                      entry.switches.day_cutoff_hour, root, log, check_id, pending)

    async def _log(self, user_id: str, slug: str, d: TypeDescriptor) -> Tuple[CheckLog, Optional[str]]:
        plans = (await self._store.plan_versions(user_id, slug)).records
        return await read_check_log(self._store, user_id, slug, d, plans)

    # ------------------------------------------------------------------------- the check

    def _day(self, check: _Check, now: datetime) -> date:
        return client_day(now, check.zone, check.cutoff)

    async def _found(self, check: _Check, first_try: bool) -> Tuple[CheckFinding, ...]:
        text = render_checker_input(await self._read(check), check.descriptor)
        setting = self._policy_of(check.project.template).execution(
            BackgroundWork.PLAN_CHECK, first_try, check.project.execution)
        found = await self._checker.run_checker(
            check.user_id, check.account_id, check.slug, setting, text, check.project.template)
        logger.info("[CoachingPlanCheck] %s: %d findings on %s", check.who, len(found), check.plan.envelope.id)
        return found

    async def _read(self, check: _Check) -> CheckerFacts:
        d, plan, log = check.descriptor, check.plan, check.log
        day = self._day(check, self._clock())
        facts = await self._reader.facts(check.user_id, check.slug, check.project.template, day, check.root.start_on)
        value = facts.value(FRAME)
        frame = frame_in_force(str(value.fields.get("value") or "") if value is not None else "",
                               log.in_force(PROGRAMME_PLAN), log.plans)
        programme: Optional[PlanRecord] = None
        if plan.plan_kind == UNIT_PLAN_ATTR:
            programme = programme_of(frame, log.in_force(PROGRAMME_PLAN), log.plans)
        else:
            frame = plan.for_           # a programme plan is for its frame, which may not be in force yet
        milestones = held_milestones(check.pending)
        values = await self._values(check, input_attributes(d, milestones), facts.values)
        progress: Tuple[ValueRecord, ...] = ()
        if PLATEAU_OPTION in milestones:
            progress = oldest_first((await self._store.history(check.user_id, check.slug, CHECK_PROGRESS)).records)
        made_by = await self._made_by(check, plan)
        unit = self._under_check(check)
        unit_made_by = await self._made_by(check, unit) if unit is not None else None
        parts = await read_copy_parts(self._store, ProgrammeRef(check.user_id, check.slug), frame,
                                      lambda held: d.pack.part_reads(frame or "", facts, held))
        return CheckerFacts(check.pending, plan, facts, frame or "", programme, values, made_by, progress, parts, unit,
                            unit_made_by)

    async def _made_by(self, check: _Check, plan: PlanRecord) -> Optional[str]:
        """The text of the step that makes such a plan; None for a step with none of its own."""
        use = check.descriptor.steps.use(plan_step(plan))
        skill = use.skill if use is not None and use.skill != COMMON_TEXT else ""
        return await self._checker.read_text(check.user_id, skill) if skill else None

    @staticmethod
    def _under_check(check: _Check) -> Optional[PlanRecord]:
        """The unit plan in force that runs under the check of this programme plan's version (PP-34)."""
        forced = check.log.in_force(UNIT_PLAN_ATTR)
        if forced is None or not forced.fields.get(UNDER_CHECK) or check.plan.envelope.id not in forced.cites:
            return None
        return check.log.plans.get(str(forced.fields.get("plan") or ""))

    async def _values(self, check: _Check, named: Tuple[str, ...],
                      read: Mapping[str, Tuple[ValueRecord, ...]]) -> Dict[str, Tuple[ValueRecord, ...]]:
        """The values in force of the attributes the milestones' inputs name: the facts' own, and a `keyed: open`
        attribute's every key, which the facts leave unread."""
        keyed = {a.key for a in KERNEL_VOCABULARY.attributes + check.descriptor.vocabulary.attributes
                 if a.key_kind is KeyKind.KEYED_OPEN}
        values = {a: tuple(read.get(a, ())) for a in named if a not in keyed}
        unread = tuple(a for a in named if a in keyed)
        if unread:
            page = await self._store.read_projection(check.user_id, check.slug, unread, {a: None for a in unread})
            for attribute in unread:
                docs = sorted((n for n in page.docs if n.attribute == attribute), key=lambda n: n.key or "")
                values[attribute] = tuple(v for n in docs for v in page.docs[n].values)
        return values

    # ------------------------------------------------------------------------- what it writes

    async def _failed(self, check: _Check, deliveries: int, error: Exception) -> Answer:
        logger.error("[CoachingPlanCheck] %s: no result (delivery %d of %d): %s: %s", check.who, deliveries,
                     MAX_CHECK_DELIVERIES, type(error).__name__, error,
                     exc_info=not isinstance(error, CheckerUnavailable))
        if deliveries < MAX_CHECK_DELIVERIES:
            return {"error": "check_failed"}, 503
        return await self._written(check, lambda reads, c, stamps: failed_writes(
            reads, status_of(c.log, c.pending), deliveries, stamps), {"failed": deliveries})

    async def _written(self, check: _Check, build: Callable[[CommitReads, _Check, Stamps], CommitWrites],
                       answer: Dict[str, Any]) -> Answer:
        """`build`'s records committed while the check is still due over the log as it is at the commit (step 4)."""
        names = CommitNames(docs=_DOCS, counters=(RecordKind.VALUE.value, RecordKind.PLAN_FINDING.value))
        for _ in range(STALE_ATTEMPTS):
            fresh = await self._due(check.user_id, check.slug, check.record)
            if isinstance(fresh, str):
                logger.info("[CoachingPlanCheck] %s: its result is dropped (%s)", check.who, fresh)
                return {"skipped": fresh}, 200
            committed = await self._store.commit(check.user_id, check.slug, names, self._apply(fresh, build))
            if committed.answer is not None:
                logger.info("[CoachingPlanCheck] %s: wrote %s", check.who, ", ".join(committed.answer))
                return answer, 200
        logger.error("[CoachingPlanCheck] %s: the programme kept changing, nothing written", check.who)
        return {"error": "stale"}, 503

    def _apply(self, check: _Check, build: Callable[[CommitReads, _Check, Stamps], CommitWrites]
               ) -> Callable[[CommitReads], CommitWrites]:
        now = self._clock()

        def apply(reads: CommitReads) -> CommitWrites:
            values: List[Optional[ValueRecord]] = [reads.doc(name).value() for name in _DOCS]
            forced = check.log.in_force(UNIT_PLAN_ATTR)
            seen = (check.check_id, forced.envelope.id if forced is not None else None)
            if tuple(v.envelope.id if v is not None else None for v in values) != seen:
                return CommitWrites()       # another write landed after the read: read and ask again
            return build(reads, check, Stamps(self._day(check, now), now, (*check.log.records, values[1])))

        return apply
