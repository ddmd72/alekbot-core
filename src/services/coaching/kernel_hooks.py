"""The kernel's part of hooks 1 and 2 (COACHING_PLATFORM_RFC §5.3.4, §5.3.7, §5.4.7, §5.7): the `coaching` tool
declared for a project whose type is a registered coaching type, its handler bound to the run, the turn summary and
the run line, the inbound contact, the status mirror and the cards whose moment code counts. The return gap joins with
the return (P21).

- **Hook 2** (`project_tools`): the tool's declaration for the project's type, from the descriptor alone (built once
  per type at construction), so every run of a generation declares the same tools; nothing for any other project.
- **Hook 1** (`run_start`): for a registered type's project it reads the programme root; a project with no root is
  no programme, and a read that fails leaves the run without its record: in both cases the handler answers every call
  with a `Tool error` and writes nothing. Otherwise it runs `settle` (a failure is logged and the run goes on: a sitting
  left open is closed by the next settle) and binds the handler to a `CoachingRun` built from what the host told it:
  the user, project and type, the user's zone and the run's origin, the client day the run's records are dated by
  (the day of the run's file, else `RECORD_DAY_KEY`, else the client day of the run's start), the turn it serves (`TURN_ID_CONTEXT_KEY`, with this
  run's attempt), and the client's words of the turn when the owner is in the run (a voice note's transcript is
  `spoken`), and the file the run quotes the client from, when the host gives one (`RUN_FILE_KEY`; one that does not
  read is logged, without its text, and the run has none). The host's `serial` binding puts the handler under the run's workspace lock.
- **The inbound contact** (§5.4.5): a run the client's own contact started (the owner in the run: origin `chat`, on
  the run's client day; a call review of their call: origin `call`, on the call's day) writes its `contact_in`
  (`contact`, create-only) after the root is read and before `settle` and the read; a failed write is logged and the
  run goes on (the day then counts as silent until another contact of the day lands).
- **The size of a sitting** (`SittingRecord.messages`): the message of a chat run is counted on the sitting open on its day
  (`heard`, the sitting service's), beside the contact and so before the record is read: what the run is shown holds it. A
  count that fails is logged and the run goes on, one message short.
- **The status mirror** (§5.4.5): after the read, the status the spans give on the run's day is written to the
  Passport's line through the host's writer (`mirror`), which writes only when the line says otherwise.
- **The summary** (`summary.render_summary`) is read after `settle` (`read`, the programme reader) for the run's
  kind: chat when the owner is in the run, the day message for the kernel's day run (`COACHING_DAY_RUN_ORIGIN`), a
  reminder's run, a call review (a run whose records carry the call's day), the kernel's plan run
  (`COACHING_PLAN_RUN_ORIGIN`), and any other run without the owner as a reminder's. Its anchor lines read the skill names the host saw in this
  generation (`ProjectRun.skill_names`); a later attempt of a turn opens with what the earlier ones recorded
  (`recorded`). A failed read shows the "record not read" line, and the handler then writes nothing.
- **The next plan** (§5.4.8, `plan_due.py`): a chat in which a plan is due reads the plan run's mark, and while a run is
  under way its summary says so in place of the planning steps' lines. A programme plan that waits for a sitting to be read
  (`plan_held`, the queue's `held`) takes them off the chat too and refuses the same calls, each in words of its own: the end
  of the reading starts its run. A run that ends with a plan due at its start and
  none under way, or that wrote `bound_for` or a `replan_trigger`, or that began in a sitting with a check's result still
  to come (its findings may land while the reply that ends the sitting is made), asks for the plan run (`plan_ahead`, the queue's `start`), within
  `PLAN_SECONDS` and after which whatever fails is logged and passed over; the day's message and the plan run ask for none.
  **A chat does none of that work while such a run stands ready for it** (`_plan_waits`): one is under way, or a sitting was open
  at the chat's start and what is due waits for its end (`PlanDue.after_sitting`), to be asked for by the run that closes it.
  A call that is work on the plan (`plan_work`) is then refused with a word that it is done after the reply. With no queue, or
  after the need's runs failed, nothing stands ready and the chat may do it.
- **The cards** (`domain/coaching/cards.py`): the card kinds the type declares for this kind of run are evaluated on the
  facts just read, and what they found goes to the host as code signals (`RunStart.cards`), which ranks and places them
  with every other card of the turn: of the kinds found, the few whose facts began last (`cards.foremost`), the others
  named in the log. They cost no read. Each is evaluated apart and for `CARD_SECONDS` at most: one that
  fails or is late is logged and left out, and the run goes on without it. A run whose record was not read has none.
- **The event** (`cards.events_of`): a run that is one moment and no other (the comeback, a pause's note, the welcome
  back, the report of a call the client spoke in) is named to the host (`RunStart.events`), which places the type's own
  entry for it.
- **The run's mode** (`RunStart.mode`): the one the type says a run has now (`TypeDescriptor.mode_now`), which the host takes
  in place of the project's stored one; the kernel knows none by name.
- **The day's message** (`domain/coaching/day_message.py`): the day run's event says which row the day has and which day
  lines; they are read back from it into `Facts.day_message`, for the type's sections and cards. The day is planned once.
- **The note on an unread step** (§5.3.7 item 4): a call that wrote by a step whose skill's text is in neither the
  history the run opened with nor what the run has loaded so far (`ProjectRun.skills_loaded`) is answered with a
  `Tool note:` naming the skill, once per step in a run; the write stands.
- **The bound programme** (`RunStart.programme`): the run and that same write, for the type's own tools
  (`bound_programme.py`), so what they record is counted and noted as the tool's; none in a run whose handler refuses.
- **The state of a sitting's plan** (`domain/coaching/sitting_state.py`): for a type whose box keeps a plan `hooks`
  declares the answer key `sitting_state`, one text for every run kind, since the key is part of the cached prefix. When
  the run ends, what a reply to the client or the review of a call said in it goes to `state`, the sitting service's
  `keep_state`; every other run's value is never read. The host awaits `finish` before the reply goes out, so whatever
  fails here is logged and passed over, and what is not kept within `STATE_SECONDS` is given up: the client's answer
  never waits for it longer. A miss is one line (`coaching.sitting_state`): what was wrong, the parts due and those not
  said, by their numbers, never the value.
- **The run line** (`coaching.run`, one per run, logged when the host's `finish` is awaited at the run's end): the
  package, the generation, the run's kind and origin, the steps at work, each anchor line placed (its skill, whether
  it was shown, whether the run then loaded it), the summary's size, the type sections cut, the records this version
  cannot show, and the tool's calls, records written, refused, flagged and corrected, its references by name that
  resolved to no record (unresolved), and what came of the state (`state`: an outcome of `StateOutcome`, `no_reply` or
  `not_asked`; "" for a type without the key), so that misses are counted against the replies that owed one. No personal
  data: the user by its first eight characters, no slug, no text. Of the cards it names the kinds found (`cards`) and
  those that failed or were late (`cards_failed`). The agenda's kinds, the day plan's row and the gate decisions join it
  with their PRs (P19, P13).
- **The attempt** a run serves is counted here: every run start of one turn id counts one more (Smart re-runs a whole
  turn on another provider with the same context, so the same id). The count is in-process, bounded to the latest
  `TURNS_COUNTED` turns and guarded by an asyncio.Lock.

Collaborators come in as callables (REQ-ARCH-22: no service imports another; REQ-ARCH-14: no service imports
infrastructure): the write service's `write`, the sitting service's `settle`, the contact service's `record`, the sitting service's `heard`, the
status mirror's `mirror`, the sitting service's `keep_state`, the plan run queue's `start`, and the tool's declaration and
handler builders.

Public interface:
    KernelRunHooks(registry, store, write, settle, declare, handler, read, recorded, clock, on_message, mirror,
                   at_end)
    .hooks() -> ProjectRunHooks
"""
import asyncio
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Set, Tuple

from ...domain.answer_field import AnswerField, AnswerOutcome
from ...domain.coaching import coaching_tool_texts as texts
from ...domain.coaching import summary_texts
from ...domain.coaching.bound_programme import BoundProgramme
from ...domain.coaching.cards import events_of, foremost, kinds_of
from ...domain.coaching.check_run import awaited
from ...domain.coaching.day_message import day_message_of
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.envelope import TurnRef
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import COMMON_TEXT, PLAN_CHECK_ATTR, Modality
from ...domain.coaching.plan_due import PlanDue, plan_due, plan_work
from ...domain.coaching.plan_run import PlanRunMark, RunState, under_way
from ...domain.coaching.plan_run_texts import PLAN_AFTER_READING, PLAN_AFTER_REPLY
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.run_kind import RunKind
from ...domain.coaching.sitting_state import SITTING_STATE, StateOutcome, state_field
from ...domain.coaching.summary import Summary, SummaryInput, render_summary
from ...domain.coaching.write_call import WriteAnswer
from ...domain.coaching_hooks import (COACHING_DAY_RUN_ORIGIN, COACHING_PLAN_RUN_ORIGIN, ProjectRun, ProjectRunHooks, ProjectView, RunEnd, RunStart,
                                     ToolHandler)
from ...domain.code_signal import CodeSignal
from ...domain.external_task_entry import REMINDER_RUN_ORIGIN
from ...domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, SPOKEN_TURN_KEY, record_day_of, run_file_of
from ...domain.turn_event import TurnEvent
from ...domain.turn_identity import TURN_ID_CONTEXT_KEY
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .at_run_end import AtRunEnd
from .card_count import CARD_SECONDS, count_cards
from .on_message import OnMessage

Write = Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]]
BoundWrite = Callable[[Mapping[str, Any]], Awaitable[WriteAnswer]]
Settle = Callable[[CoachingRun], Awaitable[Any]]
Declare = Callable[[TypeDescriptor], Dict[str, Any]]
MakeHandler = Callable[[BoundWrite], ToolHandler]
Read = Callable[[str, str, str, date, date], Awaitable[SummaryInput]]
Recorded = Callable[[CoachingRun], Awaitable[Tuple[str, ...]]]
# (user, slug, spans, day) -> None
Mirror = Callable[[str, str, Tuple[Any, ...], date], Awaitable[None]]
# (run, the key's value or None, whether the client's own message was answered) -> what came of it
CHAT_ORIGIN, CALL_ORIGIN = "chat", "call"
PLANS_NEXT = (RunKind.CHAT, RunKind.DAY_MESSAGE, RunKind.PLANNING)      # those that decide what comes next
STATE_SECONDS = 2.0             # the longest a reply waits for its state to be kept
PLAN_SECONDS = 2.0              # the longest a reply waits for the plan run to be asked for
TURNS_COUNTED = 256
RUN_LINE = "coaching.run"
STATE_LINE = "coaching.sitting_state"


async def _nothing_recorded(run: CoachingRun) -> Tuple[str, ...]:
    return ()


@dataclass
class _Tally:
    """The tool's counts over one run, for the run line."""

    calls: int = 0
    written: int = 0
    refused: int = 0
    flagged: int = 0
    corrected: int = 0
    unresolved: int = 0
    bound: bool = False

    def add(self, answer: WriteAnswer) -> None:
        self.calls += 1
        self.written += len(answer.written)
        self.refused += answer.refused
        self.flagged += answer.flagged
        self.corrected += answer.corrected
        self.unresolved += answer.unresolved
        self.bound = self.bound or answer.bound


def run_kind(run: ProjectRun) -> RunKind:
    """The summary's run kind (module docstring)."""
    if run.owner_present:
        return RunKind.CHAT
    if run.run_origin == COACHING_DAY_RUN_ORIGIN:
        return RunKind.DAY_MESSAGE
    if run.run_origin == COACHING_PLAN_RUN_ORIGIN:
        return RunKind.PLANNING
    if run.run_origin == REMINDER_RUN_ORIGIN:
        return RunKind.REMINDER
    return RunKind.CALL_REVIEW if run.context.get(RECORD_DAY_KEY) else RunKind.REMINDER


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _turn_text(context: Mapping[str, Any]) -> str:
    """The client's own words of the turn: the text of the current message's parts."""
    parts = context.get("current_message_parts") or ()
    return "\n".join(t for t in (getattr(p, "text", "") or "" for p in parts) if t.strip())


class KernelRunHooks:
    def __init__(self, registry: CoachingRegistry, store: CoachingStorePort, write: Write, settle: Settle,
                 declare: Declare, handler: MakeHandler, read: Read, recorded: Recorded = _nothing_recorded,
                 clock: Callable[[], datetime] = _utc_now, on_message: OnMessage = OnMessage(),
                 mirror: Optional[Mirror] = None, at_end: AtRunEnd = AtRunEnd()) -> None:
        self._registry = registry
        self._contact, self._heard = on_message.contact, on_message.heard
        self._mirror = mirror
        self._state, self._plan_ahead, self._plan_held = at_end.state, at_end.plan_ahead, at_end.plan_held
        self._read = read
        self._recorded = recorded
        self._store = store
        self._write = write
        self._settle = settle
        self._handler = handler
        self._clock = clock
        self._declarations = {d.package: declare(d) for d in registry.descriptors()}
        words = {d.package: [b.plan.word for b in d.boxes if b.plan is not None] for d in registry.descriptors()}
        self._answer_fields: Dict[str, Tuple[AnswerField, ...]] = {
            package: (state_field(said),) for package, said in words.items() if said and at_end.state is not None}
        self._attempts: "OrderedDict[Tuple[str, str, str], int]" = OrderedDict()
        self._lock = asyncio.Lock()

    def hooks(self) -> ProjectRunHooks:
        return ProjectRunHooks(run_start=self.run_start, project_tools=self.project_tools,
                               answer_fields=self._answer_fields, hints_stay=self._registry.hints_stay(),
                               writes_at_fold=self._registry.writes_at_fold(), own_room=self._registry.own_room())

    def project_tools(self, project: ProjectView) -> Tuple[Dict[str, Any], ...]:
        declaration = self._declarations.get(project.project_type)
        return (declaration,) if declaration is not None else ()

    async def run_start(self, project: ProjectView, run: ProjectRun) -> RunStart:
        package = project.project_type
        if package not in self._declarations or not run.user_id:
            return RunStart()
        kind = run_kind(run)
        try:
            root = await self._store.read_root(run.user_id, project.slug)
        except Exception as e:
            logger.error("[CoachingHooks] %s:%s root not read: %s: %s", run.user_id[:8], project.slug,
                         type(e).__name__, e)
            return self._refusing(run, texts.RUN_UNREAD, summary_texts.SUMMARY_UNREAD, package, kind)
        if root is None:
            return self._refusing(run, texts.NO_PROGRAMME, summary_texts.NO_PROGRAMME, package, kind)
        coaching = replace(await self._run(project, run), planning=kind is RunKind.PLANNING)
        day = coaching.day(self._registry.entry(package).switches.day_cutoff_hour)
        await asyncio.gather(self._contact_in(run, coaching, kind, day), self._count_message(coaching, kind))
        try:
            await self._settle(coaching)
        except Exception as e:      # the next run's settle closes what is left open
            logger.error("[CoachingHooks] %s:%s settle failed: %s: %s", run.user_id[:8], project.slug,
                         type(e).__name__, e, exc_info=True)
        try:
            inp = await self._read(run.user_id, project.slug, package, day, root.start_on,
                                   state=kind in PLANS_NEXT, line_state=kind is RunKind.CHAT)
        except Exception as e:      # §9: "record not read"; no write is attempted
            logger.error("[CoachingHooks] %s:%s records not read: %s: %s", run.user_id[:8], project.slug,
                         type(e).__name__, e, exc_info=True)
            return self._refusing(run, texts.RUN_UNREAD, summary_texts.SUMMARY_UNREAD, package, kind)
        inp = replace(inp, facts=replace(inp.facts, hints_given=run.hints_given))
        if self._mirror is not None:
            await self._mirror(run.user_id, project.slug, inp.facts.spans, day)
        if kind is RunKind.DAY_MESSAGE:
            event = TurnEvent.from_context(run.context)
            inp = replace(inp, facts=replace(inp.facts, day_message=day_message_of(event.lines if event else ())))
        cards, cards_failed = await self._cards(run, package, kind, inp.facts)
        recorded = await self._recorded(coaching) if coaching.turn is not None and coaching.turn.attempt > 1 else ()
        due = plan_due(inp.facts, self._registry.entry(package).descriptor)
        mark = await self._mark(run, project.slug) if kind is RunKind.CHAT and due is not None else None
        making = under_way(mark, self._clock())
        held = not making and kind is RunKind.CHAT and await self._held(run, project, due, day)
        ahead = due if making or held else None
        plan_waits = kind is RunKind.CHAT and due is not None and (
            ahead is not None or bool(inp.open_sittings) and self._plan_waits(due, mark))
        lands = due is None and bool(inp.open_sittings) and awaited(inp.facts.value(PLAN_CHECK_ATTR), day)
        summary = render_summary(replace(inp, skill_names=run.skill_names, recorded=recorded, zone=run.zone,
                                         plan_ahead=ahead, plan_held=held), kind)
        tally = _Tally()
        noted: Set[str] = set()         # the steps this run was told of

        async def write(args: Mapping[str, Any]) -> WriteAnswer:
            if plan_waits and plan_work(args):
                refusal = PLAN_AFTER_READING if held else PLAN_AFTER_REPLY
                answer = WriteAnswer(texts.call_refused(refusal), failed=True, refused=1)
                tally.add(answer)
                return answer
            answer = await self._write(coaching, args)
            tally.add(answer)
            step = str(args.get("step") or "").strip()
            note = self._unread_step(package, run, step) if answer.written and step not in noted else ""
            if not note:
                return answer
            noted.add(step)
            return replace(answer, text=f"{answer.text}\n{note}")

        async def finish(end: RunEnd) -> None:
            said = await self._keep_state(coaching, kind, end)
            self._run_line(run, package, kind, summary, inp.skipped, tally, end, said, cards, cards_failed)
            await self._ask_for_plan(run, coaching, kind, due if ahead is None else None, tally.bound or lands)

        return RunStart(summary=(summary.text,), cards=cards, handlers={texts.COACHING_TOOL: self._bound(run, self._handler(write))},
                        finish=finish, programme=BoundProgramme(coaching, write, inp.facts),
                        events=events_of(kind, inp.facts, bool(coaching.file_text)), sitting_open=bool(inp.open_sittings),
                        mode=self._registry.entry(package).descriptor.mode_now(inp.facts))

    def _plan_waits(self, due: PlanDue, mark: Optional[PlanRunMark]) -> bool:
        """Whether a run stands ready to do what is due once the sitting that is open has ended (module docstring)."""
        failed = mark is not None and mark.state == RunState.FAILED.value and mark.cause == due.cause
        return self._plan_ahead is not None and due.after_sitting is not None and not failed

    async def _held(self, run: ProjectRun, project: ProjectView, due: Optional[PlanDue], day: date) -> bool:
        """Whether what is due waits for a reading; when that cannot be told, the chat plans."""
        if self._plan_held is None or due is None:
            return False
        try:
            return await self._plan_held(run.user_id, project.slug, project.project_type, run.generation, day, due,
                                         run.begins)
        except Exception as e:
            logger.error("[CoachingHooks] %s:%s not known whether a sitting is still to be read: %s: %s", run.user_id[:8],
                         project.slug, type(e).__name__, e)
            return False

    async def _mark(self, run: ProjectRun, slug: str) -> Optional[PlanRunMark]:
        """The plan run's mark; an unread one reads as none, and the chat plans."""
        try:
            return await self._store.plan_run(run.user_id, slug)
        except Exception as e:
            logger.error("[CoachingHooks] %s:%s the plan run's mark is not read: %s: %s", run.user_id[:8], slug,
                         type(e).__name__, e)
            return None

    async def _ask_for_plan(self, run: ProjectRun, coaching: CoachingRun, kind: RunKind, due: Optional[PlanDue],
                            bound: bool) -> None:
        """The plan run asked for at a run's end (module docstring). `due`: what was due at its start with none under way.
        `bound`: another need arose, or may have, since then, so no failed one holds it back."""
        if self._plan_ahead is None or kind in (RunKind.DAY_MESSAGE, RunKind.PLANNING) or not (bound or due):
            return
        turn = coaching.turn
        key = f"{turn.id}:{turn.attempt}" if turn is not None else f"run:{coaching.now.isoformat()}"
        try:
            await asyncio.wait_for(self._plan_ahead(run.user_id, coaching.slug, key,
                                                    "" if bound or due is None else due.cause), PLAN_SECONDS)
        except Exception as e:      # the next run or the day's own look asks again
            logger.error("[CoachingHooks] %s:%s the plan run is not asked for: %s: %s", run.user_id[:8], coaching.slug,
                         type(e).__name__, e, exc_info=True)

    async def _cards(self, run: ProjectRun, package: str, kind: RunKind,
                     facts: Facts) -> Tuple[Tuple[CodeSignal, ...], Tuple[str, ...]]:
        """The cards whose moment has come, by the order declared, at most `cards.MOST_KINDS` kinds of them, and the kinds
        that failed or were late (module docstring)."""
        found, failed = await count_cards(kinds_of(self._registry.entry(package).descriptor, kind), facts, run.user_id,
                                          CARD_SECONDS)
        kept = foremost(found)
        left = [f.signals[0].kind for f in found if f.signals and f not in kept]
        if left:
            logger.info("[CoachingHooks] %s: %d cards wait, their facts are older: %s", run.user_id[:8], len(left),
                        ", ".join(left))
        return tuple(signal for f in kept for signal in f.signals), failed

    def _unread_step(self, package: str, run: ProjectRun, step: str) -> str:
        """The note on a write by a step whose skill's text is not in this generation (§5.3.7 item 4): neither in the
        history the run opened with nor loaded by the run so far. A step on the kernel's common text names no skill."""
        use = self._registry.entry(package).descriptor.steps.use(step)
        if use is None or not use.skill or use.skill == COMMON_TEXT:
            return ""
        if use.skill in run.skill_names or use.skill in tuple(run.skills_loaded()):
            return ""
        return texts.skill_not_loaded(step, use.skill)

    async def _contact_in(self, run: ProjectRun, coaching: CoachingRun, kind: RunKind, day: date) -> None:
        """The run's inbound contact, when the client's own contact started it (module docstring)."""
        if self._contact is None or kind not in (RunKind.CHAT, RunKind.CALL_REVIEW):
            return
        origin = CHAT_ORIGIN if kind is RunKind.CHAT else CALL_ORIGIN
        turn_id = coaching.turn.id if coaching.turn is not None else ""
        try:
            await self._contact(run.user_id, coaching.slug, day, origin, turn_id)
        except Exception as e:      # the day reads as silent until another contact of it lands
            logger.error("[CoachingHooks] %s:%s contact_in not written: %s: %s", run.user_id[:8], coaching.slug,
                         type(e).__name__, e, exc_info=True)

    async def _count_message(self, coaching: CoachingRun, kind: RunKind) -> None:
        if self._heard is None or kind is not RunKind.CHAT:
            return
        try:
            await self._heard(coaching)
        except Exception as e:      # the sitting's size is then one message short
            logger.error("[CoachingHooks] %s:%s the message is not counted on the open sitting: %s: %s",
                         coaching.user_id[:8], coaching.slug, type(e).__name__, e, exc_info=True)

    # ------------------------------------------------------------------------- the state of the plan

    async def _keep_state(self, coaching: CoachingRun, kind: RunKind, end: RunEnd) -> str:
        """What the run said of the plan's parts, kept; what came of it, for the run line. It never raises and is bounded
        in time (module docstring)."""
        if self._state is None or coaching.package not in self._answer_fields:
            return ""
        if kind not in (RunKind.CHAT, RunKind.CALL_REVIEW):
            return StateOutcome.NOT_DUE.value
        given = end.answer(SITTING_STATE)
        if given.outcome not in (AnswerOutcome.GIVEN, AnswerOutcome.MISSING):
            return str(given.outcome.value)
        value = given.value if given.outcome is AnswerOutcome.GIVEN else None
        try:
            step = await asyncio.wait_for(self._state(coaching, value, kind is RunKind.CHAT), STATE_SECONDS)
        except Exception as e:      # the state said before it stands, and the next reply says it anew
            logger.error("[CoachingHooks] %s:%s sitting state not kept: %s: %s", coaching.user_id[:8], coaching.slug,
                         type(e).__name__, e, exc_info=True)
            return StateOutcome.FAILED.value
        if step.outcome.missed:
            logger.warning("[CoachingState] user=%s package=%s kind=%s %s: due=%s unread=%s", coaching.user_id[:8],
                           coaching.package, kind.value, step.outcome.value, ",".join(step.due), ",".join(step.unread),
                           extra={"json_fields": {
                               "event": STATE_LINE, "user": coaching.user_id[:8], "package": coaching.package,
                               "run_kind": kind.value, "outcome": step.outcome.value, "due": list(step.due),
                               "unread": list(step.unread)}})
        return step.outcome.value

    # ------------------------------------------------------------------------- the run line

    @staticmethod
    def _run_line(run: ProjectRun, package: str, kind: RunKind, summary: Optional[Summary], skipped: int,
                  tally: _Tally, end: RunEnd, state: str = "", cards: Tuple[CodeSignal, ...] = (),
                  cards_failed: Tuple[str, ...] = ()) -> None:
        loaded = set(end.skills_loaded)
        anchors: List[Dict[str, Any]] = [
            {"name": a.name, "skill": a.skill, "shown": a.shown, "loaded": a.skill in loaded}
            for a in (summary.anchors if summary is not None else ())]
        fields: Dict[str, Any] = {
            "event": RUN_LINE, "user": run.user_id[:8], "package": package, "generation": run.generation,
            "run_kind": kind.value, "origin": run.run_origin, "read": summary is not None,
            "steps_at_work": list(summary.steps) if summary is not None else [], "anchors": anchors,
            "summary_chars": len(summary.text) if summary is not None else 0,
            "sections_cut": list(summary.cut) if summary is not None else [], "skipped": skipped,
            "calls": tally.calls, "written": tally.written, "refused": tally.refused, "flagged": tally.flagged,
            "corrected": tally.corrected, "unresolved": tally.unresolved, "state": state,
            "cards": list(dict.fromkeys(card.kind for card in cards)), "cards_failed": list(cards_failed),
        }
        logger.info("[CoachingRun] user=%s package=%s kind=%s read=%s steps=%s anchors=%d unloaded=%d cut=%d "
                    "calls=%d written=%d refused=%d flagged=%d corrected=%d unresolved=%d state=%s", fields["user"], package,
                    kind.value,
                    fields["read"], ",".join(fields["steps_at_work"]) or "-", len(anchors),
                    sum(1 for a in anchors if not a["shown"] and not a["loaded"]), len(fields["sections_cut"]),
                    tally.calls, tally.written, tally.refused, tally.flagged, tally.corrected,
                    tally.unresolved, state or "-", extra={"json_fields": fields})

    # ------------------------------------------------------------------------- the parts

    def _bound(self, run: ProjectRun, handler: ToolHandler) -> ToolHandler:
        return run.serial(handler) if run.serial is not None else handler

    def _refusing(self, run: ProjectRun, reason: str, summary: str, package: str, kind: RunKind) -> RunStart:
        tally = _Tally()

        async def write(args: Mapping[str, Any]) -> WriteAnswer:
            answer = WriteAnswer(texts.call_refused(reason), failed=True, refused=1)
            tally.add(answer)
            return answer

        async def finish(end: RunEnd) -> None:
            self._run_line(run, package, kind, None, 0, tally, end)

        return RunStart(summary=(summary,), handlers={texts.COACHING_TOOL: self._bound(run, self._handler(write))},
                        finish=finish)

    async def _attempt(self, user_id: str, slug: str, turn_id: str) -> int:
        key = (user_id, slug, turn_id)
        async with self._lock:
            attempt = self._attempts.get(key, 0) + 1
            self._attempts[key] = attempt
            self._attempts.move_to_end(key)
            while len(self._attempts) > TURNS_COUNTED:
                self._attempts.popitem(last=False)
        return attempt

    async def _run(self, project: ProjectView, run: ProjectRun) -> CoachingRun:
        context = run.context
        turn_id = str(context.get(TURN_ID_CONTEXT_KEY) or "")
        turn: Optional[TurnRef] = None
        if turn_id:
            # The turn's place in the session: the seq the store gives the next turn, read by the host with the run's
            # history (0: unknown). The turn is stored after its reply, under that seq unless another lands first.
            turn = TurnRef(id=turn_id, generation=run.generation, seq=run.seq,
                           attempt=await self._attempt(run.user_id, project.slug, turn_id))
        spoken = bool(context.get(SPOKEN_TURN_KEY))
        file = run_file_of(context.get(RUN_FILE_KEY))
        if file is None and context.get(RUN_FILE_KEY) is not None:
            logger.warning("[CoachingRun] %s:%s the run's file has no id or no text; the run goes on without it",
                           run.user_id[:8], project.slug)
        record_day = file.day if file is not None and file.day is not None else record_day_of(context.get(RECORD_DAY_KEY))
        return CoachingRun(user_id=run.user_id, slug=project.slug, package=project.project_type, zone=run.zone,
                           now=self._clock(), origin=run.run_origin,
                           modality=Modality.SPOKEN if spoken else Modality.TYPED, turn=turn,
                           turn_text=_turn_text(context) if run.owner_present else "",
                           record_day=record_day,
                           file_id=file.id if file is not None else "",
                           file_text=file.text if file is not None else "")
