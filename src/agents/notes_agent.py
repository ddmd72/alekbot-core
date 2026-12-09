"""
Notes Agent
===========

Specialist executor for proactive self-reminders — deferred instructions that fire
automatically via Cloud Scheduler, regardless of user activity.

Single intent: manage_self_reminders.
Receives a natural language query from the orchestrator and runs its own DelegationEngine loop: the three tools below
are local tools served against AgentNotePort, and `delegate_to_specialist` reaches the compute specialists the profile
leaves on. After a write the loop goes on with the same request (same tools, so the provider's cached prefix holds and
a tool error can be fixed in the same run); it ends when the model answers with text, or at the turn cap.

The answer to the orchestrator is composed by code from the record of the run's writes (`_Record`): one line per
write in call order (created / updated / deleted with label, id, local fire time, schedule in words, workspace file
and project; an update's changes old → new; a failed write's error), then the model's closing text under its own label
(only what code cannot know), then a line when the run was cut. A run with any stored write answers success and lists
its failures too; a run that stored nothing fails when a write failed or when nothing answered.

Tools:
  create_self_reminder  — text (label) + instruction (execution context) + due + optional recurrence
  update_self_reminder  — note_id + optional fields (PATCH semantics)
  delete_self_reminder  — note_id

Two-field model:
  text        — short display label (≤15 words), shown in active_reminders context block
  instruction — full execution context (no limit); this is the ONLY input when the reminder
                fires. Cloud Scheduler → WorkerHandler → UserNotificationService.notify(
                system_alert=instruction) → QuickAgent executes as a new conversation.
  workspace_file — optional, bound by code from the payload (AGENT_WORKSPACE_RFC §8.3)
  project_slug   — set by code on create when the delegate flag `about_this_project` is true in a project turn
                   (PROJECT_CHANNELS_RFC §5.8); a project turn never updates or deletes another project's reminder

Context injection:
  - Orchestrator: sees active_reminders {} summary (text + fires datetime) via RouterAgent
  - NotesAgent: sees full active_reminders block (text + instruction + due) loaded in _run()
  - Biographical facts included (include_biographical=True)

Transparency: every mutation sends notify_raw() to the user's channel (override → primary → last active). In a project
turn (the context's history id is a project session of this user, an owner turn or a background run into the workroom)
the notice goes to the turn's origin channel, the project's workroom: every project message stays in the project's
channel (PROJECT_CHANNELS_RFC §5.8). A create or update notice is a
literal notice (domain/literal_notice.py): the instruction the reminder runs, byte for byte, as the file reminder.txt,
then the name and the schedule line — shown only, nothing to confirm.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..agents.base_agent import BaseAgent
from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.agent_note import (
    ABOUT_PROJECT_FIELD, AgentNote, NoteCreate, NoteUpdate, about_project_flag, reminder_project_slug,
)
from ..domain.exceptions import WorkspaceRefused
from ..domain.literal_notice import LiteralNotice, render_literal_notice
from ..domain.local_time import wall_time_instant
from ..domain.project import HISTORY_SESSION_ID_KEY
from ..domain.retry_policy import NO_RETRY_POLICY
from ..domain.run_deadline import CURRENT_RUN_DEADLINE
from ..domain.task_complexity import TaskComplexity
from ..domain.workspace import (
    BINDING_INSTRUCTION_NOTE,
    BINDING_NOT_APPLIED,
    BINDING_ONE_REMINDER,
    ReminderField,
    binding_system_line,
    parse_reminder_field,
    validate_workspace_file,
)
from ..infrastructure.agent_config import NOTES as NOTES_CFG
from ..infrastructure.agent_manifest import Intent, NOTES as NOTES_DESCRIPTOR
from ..infrastructure.delegation_engine import DelegationEngine, DelegationResult, LocalToolHandler, ToolResult
from ..ports.agent_note_port import AgentNotePort
from ..ports.llm_port import AgentExecutionContext, LLMRequest, LLMResponse, Message, MessagePart, ToolCall
from ..ports.prompt_builder_port import PromptBuilderPort
from ..ports.recurrence_port import RecurrencePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..services.user_notification_service import UserNotificationService

_NOTES_SOFT_THRESHOLD = 20
_REMINDER_FILENAME = "reminder.txt"   # the set / updated notice's file: the instruction the reminder runs

# One schedule language for both tools. RRULE (RFC 5545) rather than a fixed
# type+interval pair: "Tuesdays and Fridays", "08:00 and 20:00" and "last Sunday of
# the month" are all one reminder, not the duplicates a single-interval model forced.
_RECURRENCE_PARAM = {
    "type": "string",
    "description": (
        "Repeat schedule as an RFC 5545 RRULE, without DTSTART — 'due' is the anchor "
        "and the first fire. Omit for a one-time reminder (the default; use it unless "
        "repetition was asked for). Time of day comes from 'due' unless BYHOUR says "
        "otherwise. Examples: "
        "FREQ=DAILY — every day at the due time; "
        "FREQ=DAILY;INTERVAL=2 — every second day; "
        "FREQ=WEEKLY;BYDAY=TU,FR — every Tuesday and Friday; "
        "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO — every other Monday; "
        "FREQ=DAILY;BYHOUR=8,20;BYMINUTE=0 — twice a day, 08:00 and 20:00; "
        "FREQ=MONTHLY;BYDAY=-1SU — the last Sunday of each month; "
        "FREQ=MONTHLY;BYMONTHDAY=1,15 — the 1st and the 15th; "
        "FREQ=MINUTELY;INTERVAL=10 — every 10 minutes (minimum INTERVAL is 5). "
        "COUNT and UNTIL are rejected — end a reminder by deleting it. For 'until X "
        "happens', write the stop condition into 'instruction': the run that sees it "
        "met deletes the reminder."
    ),
}

_TOOL_DECLARATIONS = [
    {
        "name": "create_self_reminder",
        "description": "Create a self-reminder that will fire at a specified time.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Short display label — ≤15 words. Shown in working memory context.",
                },
                "instruction": {
                    "type": "string",
                    "description": (
                        "Full execution context. This is what runs when the reminder fires — "
                        "write it as a complete, self-contained instruction with all necessary "
                        "context: what to do, why, any relevant details from the conversation. "
                        "No length limit. Never write a reminder ID into it: the ID does not "
                        "exist until this call returns, and the fired alert carries the real one. "
                        + BINDING_INSTRUCTION_NOTE
                    ),
                },
                "due": {
                    "type": "string",
                    "description": "ISO-8601 datetime in the user's local time when to fire.",
                },
                "recurrence": _RECURRENCE_PARAM,
                "complexity": {
                    "type": "string",
                    "enum": ["small_talk", "simple_analytics", "deep_reasoning"],
                    "description": (
                        "How much work the assistant puts into this reminder when it fires. You choose it now, "
                        "by what the instruction asks for; the user's own settings decide how that work is carried "
                        "out. "
                        "small_talk — the instruction only tells the user something and needs no analysis. "
                        "simple_analytics — the instruction needs a lookup or an action (the user's data, a web "
                        "search, a task or message) and a short answer from it; the right choice for most "
                        "reminders. "
                        "deep_reasoning — the instruction needs several steps of analysis, research across sources "
                        "or synthesis before the answer. "
                        "Omit it and the reminder runs as simple_analytics."
                    ),
                },
            },
            "required": ["text", "instruction", "due"],
        },
    },
    {
        "name": "update_self_reminder",
        "description": (
            "Update fields of an existing self-reminder. "
            "PATCH semantics — only provided fields are changed."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "note_id": {
                    "type": "string",
                    "description": "Reminder ID, as given in working_memory.",
                },
                "text": {
                    "type": "string",
                    "description": "New display label (≤15 words). Omit to keep unchanged.",
                },
                "instruction": {
                    "type": "string",
                    "description": "New execution context. Omit to keep unchanged. " + BINDING_INSTRUCTION_NOTE,
                },
                "due": {
                    "type": "string",
                    "description": "New ISO-8601 due datetime in user's local time. Omit to keep unchanged.",
                },
                "recurrence": {
                    **_RECURRENCE_PARAM,
                    "description": (
                        "New repeat schedule, replacing the current one. Omit to keep it "
                        "unchanged; to stop repeating use clear_recurrence. "
                        + _RECURRENCE_PARAM["description"]
                    ),
                },
                "clear_recurrence": {
                    "type": "boolean",
                    "description": (
                        "True turns a repeating reminder into a one-time one (fires once "
                        "more at 'due', then is deleted). Cannot be combined with recurrence."
                    ),
                },
                "complexity": {
                    "type": "string",
                    "enum": ["small_talk", "simple_analytics", "deep_reasoning"],
                    "description": (
                        "New depth of work when the reminder fires, chosen by what the instruction asks for: "
                        "small_talk when it only tells the user something, simple_analytics when it needs a "
                        "lookup or an action and a short answer from it, deep_reasoning when it needs several "
                        "steps of analysis, research across sources or synthesis. Omit to keep unchanged."
                    ),
                },
            },
            "required": ["note_id"],
        },
    },
    {
        "name": "delete_self_reminder",
        "description": "Delete a self-reminder by ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "note_id": {
                    "type": "string",
                    "description": "Reminder ID, as given in working_memory.",
                },
            },
            "required": ["note_id"],
        },
    },
]


def _resolve_tz(timezone_str: Optional[str]) -> ZoneInfo:
    """Resolve IANA timezone string to ZoneInfo. Falls back to UTC on invalid input."""
    if not timezone_str:
        return ZoneInfo("UTC")
    try:
        return ZoneInfo(timezone_str)
    except (ZoneInfoNotFoundError, KeyError):
        logger.warning("⚠️ [NotesAgent] Unknown timezone %r, falling back to UTC", timezone_str)
        return ZoneInfo("UTC")


def _parse_dt(value: Optional[str], user_tz: ZoneInfo) -> Optional[datetime]:
    """ISO-8601 → UTC datetime (`wall_time_instant`: a naive time is the user's wall time). None when absent,
    unreadable, or a local time the clocks skip."""
    if not value:
        return None
    try:
        return wall_time_instant(value, user_tz)
    except (ValueError, TypeError) as exc:
        logger.warning("⚠️ [NotesAgent] Could not parse datetime %r: %s", value, exc)
        return None


def _bad_due(tool: str, value: Any) -> Dict[str, str]:
    return {"error": (
        f"{tool}: 'due' {value!r} names no time. Send an ISO-8601 datetime; a local time inside the "
        "spring clock change does not exist, so pick one after it."
    )}


def _parse_complexity(value: Optional[str]) -> Optional[TaskComplexity]:
    if not value:
        return None
    try:
        return TaskComplexity(value)
    except ValueError:
        return None


def _bad_complexity(tool: str, value: Any) -> Optional[Dict[str, str]]:
    """A tool error when `complexity` was sent but is not a TaskComplexity value; None when absent or valid."""
    if not value or _parse_complexity(value) is not None:
        return None
    allowed = ", ".join(c.value for c in TaskComplexity)
    return {"error": f"{tool}: unknown 'complexity' {value!r}; use one of: {allowed}."}


_BINDABLE = ("create_self_reminder", "update_self_reminder")
_WRITE_TOOLS = (*_BINDABLE, "delete_self_reminder")   # every tool of _TOOL_DECLARATIONS: all are local


def _origin_channel(context: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """The turn's origin `(channel_id, platform)` from the context, None when either is missing. Read for a project
    turn only (`_ProjectRun` drops it outside one): an owner turn carries its workroom from the conversation handler,
    a background run into the workroom from the notification service, and delegation copies the context whole."""
    channel_id, platform = context.get("origin_channel_id"), context.get("origin_platform")
    if not channel_id or not platform:
        return None
    return str(channel_id), str(platform)


class _BindGuard:
    """A local of one `_run`, never instance state: NotesAgent is a per-user singleton and two channels can run it
    at the same time (AGENT_WORKSPACE_RFC §8.3, B3). `refuse_batch`: the model's current batch holds several
    create/update calls while the field is still unbound, so every call of that batch is refused before any runs (set
    by the run's model-call wrapper, which sees the whole batch before the engine dispatches it)."""

    def __init__(self) -> None:
        self.applied = False
        self.refuse_batch = False


# The answer to the orchestrator (composed by code, never by the model). Plain specialist text: a cut line is a
# `Tool note:`, like every code-written statement a tool result carries.
ANSWER_RESULTS_HEAD = ("What the notes specialist's tools did, in order. A refused call is followed by the corrected "
                       "call when the specialist could fix it; error texts were written for the specialist:")
ANSWER_NOTE_HEAD = "The notes specialist's note:"
ANSWER_CUT = "Tool note: the notes specialist was cut off before it finished; the lines above are what ran."
ANSWER_CUT_BEFORE_ANY_WRITE = "Tool note: the notes specialist was cut off before it changed any reminder."
ANSWER_STOPPED = "Tool note: the notes specialist stopped on an error; the lines above are what ran."
ANSWER_EMPTY = "Tool note: the notes specialist did nothing and said nothing."
# A write whose call was still running when the run was cut: the store may or may not hold it.
ANSWER_UNFINISHED = "call did not finish before the time limit; whether it changed a reminder is unknown"


@dataclass
class _Entry:
    """One write of the run, filled by the tool that ran it. `action`: created / updated / deleted, `failed` with
    `error`, or None when nothing was written and nothing failed (a change refused in a project's workroom: its
    `Tool note:` reaches the orchestrator through `_ProjectRun.summary`)."""
    tool: str
    action: Optional[str] = None
    note_id: str = ""
    note: Optional[AgentNote] = None      # as stored after a create or an update
    before: Optional[AgentNote] = None    # as read before an update or a delete (None: not found)
    error: str = ""
    active: int = 0                       # a create at or above the soft cap: the active count after it
    finished: bool = False                # the tool's handler returned (False: cut while it ran)

    def done(self, action: str, *, note_id: str, note: Optional[AgentNote] = None,
             before: Optional[AgentNote] = None, active: int = 0) -> None:
        self.action, self.note_id, self.note, self.before, self.active = action, note_id, note, before, active

    def fail(self, error: str) -> None:
        self.action, self.error = "failed", error


class _Record:
    """The writes of one `_run`, in call order (a local, never instance state). An entry is opened in the synchronous
    start of its tool's handler, so the order is the model's call order even when one batch runs in parallel."""

    def __init__(self) -> None:
        self.entries: List[_Entry] = []

    def open(self, tool: str) -> _Entry:
        entry = _Entry(tool=tool)
        self.entries.append(entry)
        return entry

    @property
    def stored(self) -> int:
        return sum(1 for e in self.entries if e.action in ("created", "updated", "deleted"))

    @property
    def failed(self) -> int:
        return sum(1 for e in self.entries if e.action == "failed")

    @property
    def unfinished(self) -> int:
        """Writes cut while they ran: the store may hold them, so the run never reports them as not done."""
        return sum(1 for e in self.entries if not e.finished and e.action is None)


class _ProjectRun:
    """The project side of one `_run` (PROJECT_CHANNELS_RFC §5.8), a local like `_BindGuard`, never instance state.
    `create_slug`: the project every create of this request stores (the flag was true in a project turn of this user);
    `turn_slug`: the project whose workroom this turn is in (None outside one); `channel`: in a project turn, the
    turn's origin `(channel_id, platform)` (the workroom), where every notice of the run goes; `stored`: a create
    stored the slug; `notes`: the code-written `Tool note:` lines the result to the orchestrator carries."""

    def __init__(self, create_slug: Optional[str] = None, turn_slug: Optional[str] = None,
                 channel: Optional[Tuple[str, str]] = None) -> None:
        self.create_slug = create_slug
        self.turn_slug = turn_slug
        self.channel = channel if turn_slug is not None else None
        self.stored = False
        self.notes: List[str] = []

    def summary(self, text: str) -> str:
        """`text`, then the project's notes after a blank line."""
        lines = list(self.notes)
        if self.stored and self.create_slug:
            lines.append(f"Tool note: every reminder created here belongs to project {self.create_slug} and fires in "
                         "its workroom.")
        return "\n\n".join(block for block in (text, "\n".join(lines)) if block)

    @property
    def in_a_project_turn(self) -> bool:
        return self.turn_slug is not None

    def refusal_for(self, note_id: str, note_slug: Optional[str]) -> Optional[str]:
        """In a project turn, why a reminder of ANOTHER project is left as it is (a `Tool note:` for the orchestrator,
        also kept in `notes`); None for this project's reminders, ordinary ones, and outside a project turn."""
        if self.turn_slug is None or not note_slug or note_slug == self.turn_slug:
            return None
        reason = (f"Tool note: reminder {note_id} belongs to project {note_slug}, and this conversation is the workroom "
                  f"of project {self.turn_slug}. A reminder's runs continue its own project's conversation, so it is "
                  f"changed only from project {note_slug}'s workroom or from a channel that is no project's workroom; "
                  "it was left as it was.")
        self.notes.append(reason)
        return reason


class NotesAgent(BaseAgent):
    """
    Specialist for self-reminders — deferred instructions that fire proactively.
    A DelegationEngine loop over the local write tools → CRUD via AgentNotePort; the answer is composed by code.
    """

    _descriptor = NOTES_DESCRIPTOR

    # A whole-execution retry would run the writes again. The same-provider retry inside _call_llm stays.
    RETRY_POLICY = NO_RETRY_POLICY

    MAX_TOKENS = NOTES_CFG.max_tokens
    MAX_TURNS = NOTES_CFG.max_turns

    def __init__(
        self,
        config: AgentConfig,
        execution_context: AgentExecutionContext,
        notes_port: AgentNotePort,
        recurrence: RecurrencePort,
        prompt_builder: Optional[PromptBuilderPort] = None,
        user_timezone: str = "UTC",
        notification_service: Optional["UserNotificationService"] = None,
        workspace_enabled: bool = False,
    ) -> None:
        super().__init__(config)
        self._set_execution_context(execution_context)
        self._llm = execution_context.provider
        self.model_name = execution_context.model_name
        self._notes = notes_port
        self._recurrence = recurrence
        self._prompt_builder = prompt_builder
        self._user_tz_name = user_timezone or "UTC"
        self._user_tz = _resolve_tz(user_timezone)
        self._notification_service = notification_service
        # False when no workspace is configured: a workspace_file is then refused (AGENT_WORKSPACE_RFC §5.5).
        self._workspace_enabled = workspace_enabled

    async def can_handle(self, message: AgentMessage) -> bool:
        if message.intent != AgentIntent.QUERY:
            return False
        return message.payload.get("intent") == Intent.MANAGE_SELF_REMINDERS

    async def execute(self, message: AgentMessage) -> AgentResponse:
        query = message.payload.get("query", "")
        user_id = message.context.get("user_id") or ""
        account_id = message.context.get("account_id") or ""

        # The coordinator spreads the delegate context into the payload (agent_coordinator._execute_sync).
        binding = parse_reminder_field(message.payload.get("workspace_file"))
        if binding.value is not None:
            refusal, binding = self._check_workspace_file(binding)
            if refusal:
                logger.info("📌 [NotesAgent] workspace_file refused: %s", refusal)
                return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=refusal)

        # PROJECT_CHANNELS_RFC §5.8: the project is read by code from the flag and the turn's history id, never from
        # the LLM; a flag outside a project turn of this user changes nothing.
        history_id = message.context.get(HISTORY_SESSION_ID_KEY)
        project = _ProjectRun(
            create_slug=reminder_project_slug(message.payload.get(ABOUT_PROJECT_FIELD), history_id, user_id),
            turn_slug=reminder_project_slug(True, history_id, user_id),
            channel=_origin_channel(message.context),
        )
        if project.create_slug is None and about_project_flag(message.payload.get(ABOUT_PROJECT_FIELD)):
            logger.info("[NotesAgent] about_this_project outside a project turn: ignored")
        self._on_agent_start(query[:60])
        start_time = time.time()
        # The run's own hard timeout (BaseAgent.process cancels at it); `_run` answers from the record before it.
        timeout_ms = message.timeout_ms if message.timeout_ms is not None else self.config.timeout_ms
        end = None if timeout_ms is None else time.monotonic() + timeout_ms / 1000

        result = await self._run(
            query, user_id, account_id, message.context, binding=binding if binding.provided else None,
            project=project, end=end,
        )

        duration_ms = int((time.time() - start_time) * 1000)

        if "error" in result:
            return AgentResponse.failure(
                task_id=message.task_id,
                agent_id=self.agent_id,
                error=result["error"],
            )

        summary = result.get("summary", "done")
        self._on_agent_success(len(summary), 0, summary)
        return AgentResponse.success(
            task_id=message.task_id,
            agent_id=self.agent_id,
            result=summary,
            confidence=1.0,
            metadata={"duration_ms": duration_ms},
        )

    def _check_workspace_file(self, field: ReminderField) -> Tuple[Optional[str], ReminderField]:
        """Before any LLM call (§8.3): a workspace is configured and the path parses. Any folder (D17); the file
        need not exist — a first run may create it. Returns (refusal, field with the normalised path)."""
        if not self._workspace_enabled:
            return "workspace_file needs the workspace, which is not configured on this deployment", field
        try:
            return None, ReminderField(value=validate_workspace_file(field.value or ""))
        except WorkspaceRefused as e:
            return str(e), field

    # ------------------------------------------------------------------
    # LLM call
    # ------------------------------------------------------------------

    async def _run(
        self,
        query: str,
        user_id: str,
        account_id: str,
        context: Optional[Dict[str, Any]] = None,
        *,
        binding: Optional[ReminderField] = None,
        project: Optional[_ProjectRun] = None,
        end: Optional[float] = None,
    ) -> Dict[str, Any]:
        """One run: `{"summary": answer}` or `{"error": answer}`. `end`: the monotonic time of the run's hard timeout
        (None: none); the loop is stopped `deadline_margin_s` before it, or before the caller's run deadline, and the
        answer is composed from the record of what ran."""
        project = project or _ProjectRun()
        if not self._prompt_builder:
            raise ValueError("NotesAgent requires prompt_builder")
        system_prompt = await self._prompt_builder.build_for_agent(
            agent_type="notes",
            user_id=user_id,
            account_id=account_id,
            include_biographical=True,
        )

        active_notes = await self._notes.list_active_notes(user_id, as_of=datetime.now(timezone.utc))
        if active_notes:
            lines = []
            for n in active_notes:
                due_str = n.due.astimezone(self._user_tz).strftime("%Y-%m-%d %H:%M %Z") if n.due else "no due"
                # Every stored field the tools can write, so an edit is never blind:
                # the rule verbatim (it is what update_self_reminder takes), the
                # execution tier, and the last fire.
                rec_str = f", rrule: {n.recurrence}" if n.recurrence else ""
                cx_str = f", complexity: {n.complexity.value}" if n.complexity else ""
                fired_str = (
                    f", last fired: {n.last_fired.astimezone(self._user_tz).strftime('%Y-%m-%d %H:%M %Z')}"
                    if n.last_fired else ""
                )
                lines.append(
                    f"  - [{n.note_id}] \"{n.text}\" | fires: {due_str}"
                    f"{rec_str}{cx_str}{fired_str}"
                )
                lines.append(f"    instruction: {n.instruction}")
                if n.workspace_file:
                    lines.append(f"    workspace file: workspace:{n.workspace_file}")
            system_prompt += "\n\nactive_reminders {\n" + "\n".join(lines) + "\n}"

        # The three write tools are local; the delegate tool, when the profile leaves an intent on, goes through the
        # engine's dispatch to the coordinator.
        tools = list(_TOOL_DECLARATIONS)
        offered: List[Dict[str, Any]] = []
        if self.coordinator:
            available = await self.coordinator.available_intents_for(self._descriptor, user_id)
            if available:
                tools.append(self._build_delegate_tool_declaration(available))
                offered = list(available)

        user_text = query or "(no instruction)"
        if binding is not None:
            # Code tells the LLM what will happen (B3); a matching sentence is in the instruction descriptions.
            user_text += "\n\n" + binding_system_line(binding)
        base = LLMRequest(
            model_name=self.model_name,
            system_instruction=system_prompt,
            messages=[Message(role="user", parts=[MessagePart(text=user_text)])],
            tools=tools,
            max_tokens=self.MAX_TOKENS,
        )
        guard = _BindGuard()
        record = _Record()

        async def call_llm(request: LLMRequest, turn: int = 0) -> LLMResponse:
            response = await self._call_llm(request, turn)
            bindable = [tc for tc in response.tool_calls if tc.name in _BINDABLE]
            # B3: the field belongs to one reminder; a batch with several create/update calls is refused whole.
            guard.refuse_batch = binding is not None and not guard.applied and len(bindable) > 1
            return response

        handlers = {name: self._write_handler(name, user_id, account_id, binding, guard, project, record)
                    for name in _WRITE_TOOLS}
        # The whole incoming context: it carries the delegation call chain (a cycle through notes would otherwise be
        # invisible to the coordinator's guard) and the session / origin channel that async delivery routes on.
        engine_context = {**(context or {}), "user_id": user_id, "account_id": account_id}
        engine = asyncio.ensure_future(DelegationEngine(self.coordinator).execute(
            call_llm=call_llm, base_request=base, context=engine_context, max_turns=self.MAX_TURNS,
            calling_agent_id=self.agent_id, local_tools=handlers, allow_delegation=bool(offered),
            offered_intents=frozenset(item["name"] for item in offered)))
        outcome: Optional[DelegationResult] = None
        ending: Optional[str] = None      # the closing Tool note: cut (turn cap, deadline) or stopped (an error)
        deadline = self._deadline(end)
        try:
            done, _ = await asyncio.wait({engine}, timeout=None if deadline is None
                                         else max(0.0, deadline - time.monotonic()))
            if engine in done:
                outcome = engine.result()
                if outcome.failed:
                    ending = ANSWER_CUT if record.stored else ANSWER_CUT_BEFORE_ANY_WRITE
            else:
                logger.warning("⏳ [NotesAgent] user=%s deadline reached after %s write(s); answering from the record",
                               user_id[:8], record.stored)
                ending = ANSWER_CUT if record.stored or record.unfinished else ANSWER_CUT_BEFORE_ANY_WRITE
        except Exception as exc:
            if not record.stored:
                logger.warning("⚠️ [NotesAgent] user=%s loop ended with %s before any write", user_id[:8],
                               type(exc).__name__)
                raise          # nothing was stored: the run fails as any agent's does
            # A stored write must reach the orchestrator: answer from the record.
            logger.warning("⚠️ [NotesAgent] user=%s loop ended with %s after %s write(s); answering from the record",
                           user_id[:8], type(exc).__name__, record.stored)
            ending = ANSWER_STOPPED
        finally:
            if not engine.done():
                engine.cancel()
            await asyncio.gather(engine, return_exceptions=True)
        note = (outcome.text or "").strip() if outcome is not None else ""
        answer = project.summary(self._binding_note(self._compose(record, note, ending), binding, guard))
        logger.info("[NotesAgent] user=%s writes=%s failed=%s unfinished=%s ended=%s", user_id[:8], record.stored,
                    record.failed, record.unfinished, {None: "answer", ANSWER_STOPPED: "error"}.get(ending, "cut"))
        # Success: anything stored or possibly stored; or nothing failed and something answered (the model's text, a
        # project refusal). A write cut while it ran is never reported as not done: the orchestrator would repeat it.
        if record.stored or record.unfinished or (not record.failed and (note or project.notes)):
            return {"summary": answer}
        return {"error": answer if answer.strip() else ANSWER_EMPTY}

    @staticmethod
    def _deadline(end: Optional[float]) -> Optional[float]:
        """When the loop stops (monotonic): `deadline_margin_s` before the run's own hard timeout or the caller's run
        deadline, whichever comes first; None with neither."""
        ends = [t for t in (end, CURRENT_RUN_DEADLINE.get()) if t is not None]
        return min(ends) - NOTES_CFG.deadline_margin_s if ends else None

    def _write_handler(self, name: str, user_id: str, account_id: str, binding: Optional[ReminderField],
                       guard: _BindGuard, project: _ProjectRun, record: _Record) -> LocalToolHandler:
        """The local handler of one write tool. The tool result the model reads is the dict `_execute_tool` returns,
        as before; the write itself goes into `record`. Everything up to the first await runs in call order (the
        record's order, the binding guard)."""

        async def handle(call: ToolCall) -> ToolResult:
            entry = record.open(name)
            result = await run(call, entry)
            entry.finished = True     # not reached when the run is cut while the call runs
            return result

        async def run(call: ToolCall, entry: _Entry) -> ToolResult:
            bind_now: Optional[ReminderField] = None
            if guard.refuse_batch:
                result: Dict[str, Any] = {"error": BINDING_ONE_REMINDER}
            else:
                if binding is not None and name in _BINDABLE and not guard.applied:
                    bind_now, guard.applied = binding, True
                try:
                    result = await self._execute_tool(name, call.args or {}, user_id, account_id, binding=bind_now,
                                                      project=project, entry=entry)
                except Exception as exc:
                    # A store refusal (the hard cap, a note deleted meanwhile): the model reads it and may fix it.
                    logger.warning("⚠️ [NotesAgent] %s raised %s: %s", name, type(exc).__name__, exc)
                    result = {"error": f"{name}: {exc}"}
            if "error" in result:
                entry.fail(str(result["error"]))
                if bind_now is not None:
                    guard.applied = False     # the field still waits for the one reminder a retry writes
            return ToolResult(name=name, result_str=str(result), failed="error" in result)

        return handle

    def _compose(self, record: _Record, note: str, ending: Optional[str]) -> str:
        """Every write in call order, the model's note, and the closing line when the run was cut or stopped."""
        # The active count read at a create is current only when no later write of the run added or removed one.
        counting = [e for e in record.entries if e.action in ("created", "deleted") or not e.finished]
        last = counting[-1] if counting else None
        lines = [self._receipt_line(e, count=e is last)
                 for e in record.entries if e.action is not None or not e.finished]
        blocks: List[str] = []
        if lines:
            blocks.append("\n".join([ANSWER_RESULTS_HEAD, *lines]))
        if note:
            blocks.append(f"{ANSWER_NOTE_HEAD}\n{note}")
        if ending:
            blocks.append(ending)
        return "\n\n".join(blocks)

    def _receipt_line(self, e: _Entry, *, count: bool = False) -> str:
        """One write as the orchestrator reads it; every value from the store, never from the model's arguments.
        `count`: show a create's active count (it is still current)."""
        if not e.finished and e.action is None:
            return f"- {e.tool} {ANSWER_UNFINISHED}"
        if e.action == "failed":
            # The tool result names the tool for the model; the line already does.
            return f"- {e.tool} call refused: {e.error.removeprefix(e.tool + ': ')}"
        if e.action == "deleted":
            if e.before is None:
                return f"- deleted reminder {e.note_id}"
            return (f"- deleted \"{e.before.text}\" (id {e.note_id}), which was set to fire "
                    f"{self._schedule(e.before)}")
        note = e.note
        if note is None:     # never: a create and an update always record the stored note
            return f"- {e.action} reminder {e.note_id}"
        # A create's project is stated once, by the project's note after the composition.
        place = self._place(note, project=e.action != "created")
        line = f"- {e.action} \"{note.text}\" (id {note.note_id}): fires {self._schedule(note)}{place}"
        if e.action == "updated":
            changes = self._changes(e.before, note) if e.before is not None else []
            line += "; changed: " + ("; ".join(changes) if changes else "nothing")
        if e.active and count:
            line += f" · now {e.active} active reminders, at or above the soft cap of {_NOTES_SOFT_THRESHOLD}"
        return line

    def _schedule(self, note: AgentNote) -> str:
        """`<local fire time>, one-time` or `<local fire time>, repeats <rule in words>`."""
        return self._fmt_due(note.due) + (f", repeats {self._recurrence.describe(note.recurrence)}"
                                          if note.recurrence else ", one-time")

    def _place(self, note: AgentNote, *, project: bool = True) -> str:
        return (f" · workspace file {note.workspace_file}" if note.workspace_file else "") \
            + (self._fmt_project(note.project_slug) if project else "")

    def _changes(self, before: AgentNote, after: AgentNote) -> List[str]:
        """What an update changed, old → new. The instruction is named, not quoted: the user's notice shows it."""
        def rule(r: Optional[str]) -> str:
            return self._recurrence.describe(r) if r else "one-time"

        def tier(c: Optional[TaskComplexity]) -> str:
            return c.value if c else "default"

        out: List[str] = []
        if before.text != after.text:
            out.append(f"label \"{before.text}\" → \"{after.text}\"")
        if before.instruction != after.instruction:
            out.append("instruction rewritten")
        if before.due != after.due:
            out.append(f"fire time {self._fmt_due(before.due)} → {self._fmt_due(after.due)}")
        if before.recurrence != after.recurrence:
            out.append(f"schedule {rule(before.recurrence)} → {rule(after.recurrence)}")
        if before.complexity != after.complexity:
            out.append(f"complexity {tier(before.complexity)} → {tier(after.complexity)}")
        if before.workspace_file != after.workspace_file:
            out.append(f"workspace file {before.workspace_file or 'none'} → {after.workspace_file or 'none'}")
        return out

    # ------------------------------------------------------------------
    # Tool execution
    # ------------------------------------------------------------------

    async def _execute_tool(
        self,
        name: str,
        args: Dict[str, Any],
        user_id: str,
        account_id: str,
        *,
        binding: Optional[ReminderField] = None,
        project: Optional[_ProjectRun] = None,
        entry: Optional[_Entry] = None,
    ) -> Any:
        """Run one write; the returned dict is the tool result the model reads. `entry`: where a stored write is
        recorded for the answer to the orchestrator (None: not recorded)."""
        project = project or _ProjectRun()
        entry = entry or _Entry(tool=name)
        if args.get("_parse_error") == "truncated_json":
            return {"error": (
                f"Tool arguments for {name} were truncated by the model API "
                f"(likely max_tokens reached during JSON generation). "
                f"Retry with a shorter 'instruction' or 'text' field."
            )}

        if name == "create_self_reminder":
            due = _parse_dt(args.get("due"), self._user_tz)
            if due is None:
                if args.get("due"):
                    return _bad_due(name, args.get("due"))
                return {"error": "create_self_reminder requires 'due' field (ISO-8601 datetime)."}
            complexity_error = _bad_complexity(name, args.get("complexity"))
            if complexity_error:
                return complexity_error
            try:
                rule = self._normalize_rule(args.get("recurrence"))
            except ValueError as exc:
                return {"error": str(exc)}
            if rule:
                snapped = self._recurrence.first_occurrence(
                    rule, not_before=due, tz=self._user_tz_name
                )
                if snapped is None:
                    return {"error": f"Recurrence {rule!r} yields no occurrence after the due date."}
                # "Tue and Fri" proposed with a Wednesday due must fire Friday — the
                # rule owns the schedule, the proposed due only says "not before".
                due = snapped
            instruction = args.get("instruction", "")
            note = await self._notes.create_note(NoteCreate(
                user_id=user_id,
                text=args.get("text", ""),
                instruction=instruction,
                due=due,
                recurrence=rule,
                complexity=_parse_complexity(args.get("complexity")),
                workspace_file=binding.value if binding else None,
                project_slug=project.create_slug,
            ))
            if project.create_slug:
                project.stored = True
            entry.done("created", note_id=note.note_id, note=note)   # stored: recorded before anything else can fail
            result: Dict[str, Any] = {"note_id": note.note_id, "status": "created"}
            active = await self._active_count(user_id)
            if active is not None and active >= _NOTES_SOFT_THRESHOLD:
                entry.active = active
                result["alert"] = (
                    f"There are now {active} active reminders; the soft cap is {_NOTES_SOFT_THRESHOLD}. Code reports "
                    "this count to the orchestrator. Delete no reminder this request did not name."
                )
            notice = render_literal_notice(
                f"📌 Reminder set: \"{note.text}\"", note.instruction,
                filename=_REMINDER_FILENAME, title=note.text or _REMINDER_FILENAME,
                lines=[self._fmt_due(note.due) + self._fmt_recurrence(note.recurrence)
                       + self._fmt_binding(binding, creating=True) + self._fmt_project(project.create_slug)],
            )
            await self._notify(user_id, account_id, notice.message, literal=True, attachment=notice,
                               channel=project.channel)
            return result

        if name == "update_self_reminder":
            note_id = str(args.get("note_id") or "").strip()
            if not note_id:
                return {"error": "update_self_reminder requires non-empty 'note_id'. Read it from active_reminders block; never fabricate or omit."}
            # Read once: the project check, the anchor of a new rule, and the answer's old → new.
            before = await self._notes.get_note(user_id=user_id, note_id=note_id)
            refused = self._other_project(note_id, before, project)
            if refused is not None:
                return refused
            clear_recurrence = bool(args.get("clear_recurrence"))
            try:
                rule = self._normalize_rule(args.get("recurrence"))
            except ValueError as exc:
                return {"error": str(exc)}
            if clear_recurrence and rule:
                return {"error": "Pass either 'recurrence' or 'clear_recurrence', not both."}

            due = _parse_dt(args.get("due"), self._user_tz)
            if due is None and args.get("due"):
                return _bad_due(name, args.get("due"))
            complexity_error = _bad_complexity(name, args.get("complexity"))
            if complexity_error:
                return complexity_error
            if rule:
                # A new rule must own the schedule, so the fire time is snapped onto
                # it — against the new due when given, otherwise the stored one.
                anchor = due or (before.due if before is not None else None)
                if anchor is None:
                    return {"error": f"Reminder {note_id!r} not found."}
                snapped = self._recurrence.first_occurrence(
                    rule, not_before=anchor, tz=self._user_tz_name
                )
                if snapped is None:
                    return {"error": f"Recurrence {rule!r} yields no occurrence after the due date."}
                due = snapped
            if before is None:
                return {"error": f"Reminder {note_id!r} not found."}

            note = await self._notes.update_note(NoteUpdate(
                note_id=note_id,
                user_id=user_id,
                text=args.get("text"),
                instruction=args.get("instruction"),
                due=due,
                recurrence=rule,
                complexity=_parse_complexity(args.get("complexity")),
                clear_recurrence=clear_recurrence,
                workspace_file=binding.value if binding else None,
                clear_workspace_file=bool(binding and binding.clear),
            ))
            # The stored instruction after the update: what the reminder will run, changed in this call or not.
            notice = render_literal_notice(
                f"📝 Reminder updated: \"{note.text}\"", note.instruction,
                filename=_REMINDER_FILENAME, title=note.text or _REMINDER_FILENAME,
                lines=[self._fmt_due(note.due) + self._fmt_recurrence(note.recurrence)
                       + self._fmt_binding(binding, creating=False)],
            )
            await self._notify(user_id, account_id, notice.message, literal=True, attachment=notice,
                               channel=project.channel)
            entry.done("updated", note_id=note.note_id, note=note, before=before)
            return {"note_id": note.note_id, "status": "updated"}

        if name == "delete_self_reminder":
            note_id = str(args.get("note_id") or "").strip()
            if not note_id:
                return {"error": "delete_self_reminder requires non-empty 'note_id'. Read it from active_reminders block; never fabricate or omit."}
            # Read once: the project check and the answer's label and fire time (the store decides what is deleted).
            before = await self._notes.get_note(user_id=user_id, note_id=note_id)
            refused = self._other_project(note_id, before, project)
            if refused is not None:
                return refused
            deleted = await self._notes.delete_note(note_id=note_id, user_id=user_id)
            if not deleted:
                return {"error": f"Reminder {note_id!r} not found or does not belong to this user."}
            await self._notify(user_id, account_id, f"🗑️ Reminder deleted: ID {note_id}", channel=project.channel)
            entry.done("deleted", note_id=note_id, before=before)
            return {"note_id": note_id, "status": "deleted"}

        return {"error": f"unknown tool: {name}"}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _normalize_rule(self, raw: Any) -> Optional[str]:
        """Tool argument → canonical RRULE, or None when no schedule was given.

        Raises ``ValueError`` carrying the port's reason — returned to the LLM as a
        tool error so it can correct the rule instead of silently storing a broken one.
        """
        text = str(raw or "").strip()
        if not text:
            return None
        try:
            return self._recurrence.normalize(text)
        except ValueError as exc:
            raise ValueError(f"Invalid recurrence rule {text!r}: {exc}") from exc

    @staticmethod
    def _other_project(note_id: str, note: Optional[AgentNote], project: _ProjectRun) -> Optional[Dict[str, Any]]:
        """In a project turn, the refusal of a change to a reminder of ANOTHER project (PROJECT_CHANNELS_RFC §5.8): its
        runs continue that project's conversation, which this workroom's members do not read. The refusal is not an
        error: it is noted for the orchestrator (`Tool note:`) and the request's other changes stand. None: go on.
        `note`: the reminder as read before the change (None: not found)."""
        if not project.in_a_project_turn:
            return None
        reason = project.refusal_for(note_id, note.project_slug if note is not None else None)
        if reason is None:
            return None
        logger.info("📌 [NotesAgent] change of a reminder of another project refused in a project's workroom")
        return {"note_id": note_id, "status": "refused", "reason": reason}

    def _fmt_due(self, due: datetime) -> str:
        """Format UTC datetime as user-local string for transparency notifications."""
        return due.astimezone(self._user_tz).strftime("%d %b %Y %H:%M %Z")

    def _fmt_recurrence(self, rule: Optional[str]) -> str:
        """User-facing schedule suffix — phrased, never the raw rule."""
        return f" (repeats {self._recurrence.describe(rule)})" if rule else ""

    @staticmethod
    def _fmt_binding(binding: Optional[ReminderField], *, creating: bool) -> str:
        """Receipt suffix (§8.3): ' · workspace file <path>'; on clear ' · workspace file removed'."""
        if binding is None:
            return ""
        if binding.value:
            return f" · workspace file {binding.value}"
        if binding.clear and not creating:
            return " · workspace file removed"
        return ""

    @staticmethod
    def _fmt_project(slug: Optional[str]) -> str:
        """Receipt suffix (PROJECT_CHANNELS_RFC §5.8): ' · fires in project <slug>' for a project's reminder."""
        return f" · fires in project {slug}" if slug else ""

    @staticmethod
    def _binding_note(summary: str, binding: Optional[ReminderField], guard: _BindGuard) -> str:
        """`summary`, then after a blank line a `Tool note:` when the request's workspace file was bound to nothing."""
        if binding is None or guard.applied:
            return summary
        line = f"Tool note: {BINDING_NOT_APPLIED}: no reminder was created or updated in this request."
        return f"{summary}\n\n{line}" if summary else line

    async def _active_count(self, user_id: str) -> Optional[int]:
        """The active reminders after a create, for the soft-cap hint; None when the read fails (best effort: the
        create is already stored and recorded)."""
        try:
            return len(await self._notes.list_active_notes(user_id, as_of=datetime.now(timezone.utc)))
        except Exception as exc:
            logger.warning("⚠️ [NotesAgent] active reminders not counted after a create: %s", type(exc).__name__)
            return None

    async def _notify(self, user_id: str, account_id: str, text: str, *, literal: bool = False,
                      attachment: Optional[LiteralNotice] = None, channel: Optional[Tuple[str, str]] = None) -> None:
        """Best-effort transparency notification — failure is logged and swallowed. `literal`: the text carries the
        reminder's words, which the model wrote; the platform shows them and obeys nothing in them. The set / updated
        notices are literal notices (`attachment`): the instruction the reminder runs, byte for byte, in
        `reminder.txt`, then the name and the schedule line. `channel`: a project turn's workroom `(channel_id,
        platform)`, passed as the override; outside a project turn none, and the service's own chain decides."""
        if not self._notification_service:
            return
        try:
            extra: Dict[str, Any] = {"literal": True} if literal else {}
            if attachment is not None and attachment.text:   # no instruction: no file to show
                extra["attachment"] = attachment
            if channel is not None:
                extra["channel_id_override"], extra["platform_override"] = channel
            await self._notification_service.notify_raw(
                user_id=user_id,
                account_id=account_id,
                text=text,
                **extra,
            )
        except Exception as exc:
            logger.warning("⚠️ [NotesAgent] notify_raw failed: %s", exc)
