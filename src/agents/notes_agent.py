"""
Notes Agent
===========

Specialist executor for proactive self-reminders — deferred instructions that fire
automatically via Cloud Scheduler, regardless of user activity.

Single intent: manage_self_reminders.
Receives a natural language query from the orchestrator, selects the right tool via
one LLM call, executes CRUD directly against AgentNotePort, and returns a brief status.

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

import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..agents.base_agent import BaseAgent
from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse, AgentStatus
from ..domain.agent_note import (
    ABOUT_PROJECT_FIELD, NoteCreate, NoteUpdate, about_project_flag, reminder_project_slug,
)
from ..domain.exceptions import WorkspaceRefused
from ..domain.literal_notice import LiteralNotice, render_literal_notice
from ..domain.local_time import wall_time_instant
from ..domain.project import HISTORY_SESSION_ID_KEY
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
from ..ports.agent_note_port import AgentNotePort
from ..ports.llm_port import AgentExecutionContext, LLMRequest, Message, MessagePart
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
    at the same time (AGENT_WORKSPACE_RFC §8.3, B3)."""

    def __init__(self) -> None:
        self.applied = False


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
        lines = list(self.notes)
        if self.stored and self.create_slug:
            lines.append(f"Tool note: every reminder created here belongs to project {self.create_slug} and fires in "
                         "its workroom.")
        return "\n".join([text, *lines]) if lines else text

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
    One LLM call to parse natural language → CRUD via AgentNotePort.
    """

    _descriptor = NOTES_DESCRIPTOR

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

        result = await self._run(
            query, user_id, account_id, message.context, binding=binding if binding.provided else None,
            project=project,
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
    ) -> Dict[str, Any]:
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

        # Build tool declarations: CRUD tools + delegation tool (if coordinator available)
        tools = list(_TOOL_DECLARATIONS)
        if self.coordinator:
            available = await self.coordinator.available_intents_for(self._descriptor, user_id)
            if available:
                tools.append(self._build_delegate_tool_declaration(available))

        user_text = query or "(no instruction)"
        if binding is not None:
            # Code tells the LLM what will happen (B3); a matching sentence is in the instruction descriptions.
            user_text += "\n\n" + binding_system_line(binding)
        messages = [Message(role="user", parts=[MessagePart(text=user_text)])]
        guard = _BindGuard()
        binding_refused = False

        for turn in range(self.MAX_TURNS):
            request = LLMRequest(
                model_name=self.model_name,
                system_instruction=system_prompt,
                messages=messages,
                tools=tools,
                max_tokens=self.MAX_TOKENS,
            )
            response = await self._call_llm(request, turn=turn)

            # Text response (no tool calls) — LLM is returning an error or summary
            if not response.tool_calls:
                text = response.text or ""
                if text:
                    return {"summary": project.summary(self._binding_note(text, binding, guard))}
                return {"error": "LLM did not select a tool or provide a response."}

            bindable = [tc for tc in response.tool_calls if tc.name in _BINDABLE]
            if binding is not None and not guard.applied and len(bindable) > 1:
                # B3: the field belongs to one reminder. Refuse every call of this response before any runs.
                refused = [(tc, str({"error": BINDING_ONE_REMINDER})) for tc in response.tool_calls]
                messages.extend(self._build_tool_turn(response, refused))
                binding_refused = True
                continue

            # Process ALL tool calls in this response
            has_delegation = False
            crud_results = []

            # Execute all tool calls, collect results
            tool_results = []
            for tc in response.tool_calls:
                if tc.name == "delegate_to_specialist":
                    has_delegation = True
                    args = tc.args or {}
                    intent = args.get("intent", "")
                    delegate_query = args.get("query", "")
                    self._on_delegation(intent, delegate_query)
                    # Forward the whole incoming context, not just the two ids: it
                    # carries the delegation call chain (a cycle through notes would
                    # otherwise be invisible to the coordinator's guard) as well as
                    # session_id / origin_channel_id that async delivery routes on.
                    delegate_response = await self.coordinator.handle_delegation(
                        intent=intent,
                        query=delegate_query,
                        context={
                            **(context or {}),
                            "user_id": user_id,
                            "account_id": account_id,
                        },
                        calling_agent_id=self.agent_id,
                    )
                    if delegate_response.status != AgentStatus.SUCCESS and delegate_response.error:
                        result_text = f"Tool error: {delegate_response.error}"
                    else:
                        result_text = str(delegate_response.result) if delegate_response.result else "No result"
                    tool_results.append((tc, result_text))
                else:
                    bind_now = binding if (binding is not None and tc.name in _BINDABLE and not guard.applied) else None
                    if bind_now is not None:
                        guard.applied = True
                    result = await self._execute_tool(
                        tc.name, tc.args or {}, user_id, account_id, binding=bind_now, project=project,
                    )
                    crud_results.append(result)
                    tool_results.append((tc, str(result)))

            # Append formatted tool turn to message history
            messages.extend(self._build_tool_turn(response, tool_results))

            if crud_results:
                # Feed results back to LLM for a text summary (no tools — force text response)
                summary_request = LLMRequest(
                    model_name=self.model_name,
                    system_instruction=system_prompt,
                    messages=messages,
                    max_tokens=self.MAX_TOKENS,
                )
                summary_response = await self._call_llm(summary_request, turn=turn + 1)
                summary = summary_response.text or "Operation completed."
                # Check for errors in any CRUD result
                errors = [r.get("error") for r in crud_results if isinstance(r, dict) and r.get("error")]
                if errors:
                    return {"error": "; ".join(errors)}
                return {"summary": project.summary(self._binding_note(summary, binding, guard))}

            if has_delegation:
                continue  # next turn — LLM will use delegation results

        if binding_refused:
            return {"error": BINDING_ONE_REMINDER}
        return {"error": "Max turns exceeded without completing the operation."}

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
    ) -> Any:
        project = project or _ProjectRun()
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
            result: Dict[str, Any] = {"note_id": note.note_id, "status": "created"}
            active = await self._notes.list_active_notes(user_id, as_of=datetime.now(timezone.utc))
            if len(active) >= _NOTES_SOFT_THRESHOLD:
                result["alert"] = (
                    f"You now have {len(active)} active reminders "
                    f"(soft cap: {_NOTES_SOFT_THRESHOLD}). "
                    "Review working_memory and delete stale reminders."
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
            refused = await self._other_project(note_id, user_id, project)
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
                anchor = due or await self._current_due(note_id, user_id)
                if anchor is None:
                    return {"error": f"Reminder {note_id!r} not found."}
                snapped = self._recurrence.first_occurrence(
                    rule, not_before=anchor, tz=self._user_tz_name
                )
                if snapped is None:
                    return {"error": f"Recurrence {rule!r} yields no occurrence after the due date."}
                due = snapped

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
            return {"note_id": note.note_id, "status": "updated"}

        if name == "delete_self_reminder":
            note_id = str(args.get("note_id") or "").strip()
            if not note_id:
                return {"error": "delete_self_reminder requires non-empty 'note_id'. Read it from active_reminders block; never fabricate or omit."}
            refused = await self._other_project(note_id, user_id, project)
            if refused is not None:
                return refused
            deleted = await self._notes.delete_note(note_id=note_id, user_id=user_id)
            if not deleted:
                return {"error": f"Reminder {note_id!r} not found or does not belong to this user."}
            await self._notify(user_id, account_id, f"🗑️ Reminder deleted: ID {note_id}", channel=project.channel)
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

    async def _other_project(self, note_id: str, user_id: str, project: _ProjectRun) -> Optional[Dict[str, Any]]:
        """In a project turn, the refusal of a change to a reminder of ANOTHER project (PROJECT_CHANNELS_RFC §5.8): its
        runs continue that project's conversation, which this workroom's members do not read. The refusal is not an
        error: it is noted for the orchestrator (`Tool note:`) and the request's other changes stand. None: go on."""
        if not project.in_a_project_turn:
            return None
        note = await self._notes.get_note(user_id=user_id, note_id=note_id)
        reason = project.refusal_for(note_id, note.project_slug if note is not None else None)
        if reason is None:
            return None
        logger.info("📌 [NotesAgent] change of a reminder of another project refused in a project's workroom")
        return {"note_id": note_id, "status": "refused", "reason": reason}

    async def _current_due(self, note_id: str, user_id: str) -> Optional[datetime]:
        note = await self._notes.get_note(user_id=user_id, note_id=note_id)
        return note.due if note else None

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
        if binding is None or guard.applied:
            return summary
        return f"{summary}\n({BINDING_NOT_APPLIED}: no reminder was created or updated in this request.)"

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
