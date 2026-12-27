"""
Projects Agent
==============

The projects specialist behind `manage_project` (alek-ops design `project_conversational_management.md`, slice S1):
the owner's projects, reached by Smart with a natural-language instruction (the owner's own description of the work, or
his question about a project). It runs its own DelegationEngine loop over its local tools
(`infrastructure/project_management_tools.py`): two reads and the proposals the place offers (a new project or a bind
outside a project's channel; a module attached or removed, another model or the channel unbound inside it; the
project's close inside it or in the main chat), and delegates nothing.

The principle it serves: the owner describes the work; the specialist proposes the whole setup (name, type, modules,
Brief, model) with a reason for each part; the owner confirms with one click. Nobody remembers a module name or a tier.

The gate, in code and before any model call: the owner's own interactive chat turn on Slack (the button lives there),
reached straight from that turn's Smart (the call chain is exactly this agent), a projects service in this deployment,
and a place where projects are managed (`ProjectManagementService.place`: his project's channel, an unbound channel that
passes every BIND check, or his primary chat), read fresh here whatever Smart read. A refusal is a success carrying one
code-written line (`ANSWER_UNAVAILABLE_*`).

The project inbox (docs/10_rfcs/PROJECT_INBOX_RFC.md §4.4) widens the gate for sending only, decided first: the owner's
request in a voice call (call chain exactly `VOICE_CALL_CHAIN` then this agent: place VOICE) and a run `notify` started
(chain exactly this agent: place BACKGROUND) are served with the list and the send (and, on a call, the withdrawal);
the owner's primary chat on any other platform than Slack with the reads, the send and the withdrawal, never a
proposal. The send's provenance (`InboxSender`) is read here from the run's context, and the quote from the delegation
payload's `quoted_owner_words`; no tool argument names either.

The model sees its prompt (profile `projects`), then a state block after the cache boundary: where the turn is (with the
place's open proposal, which a correction builds on), the built types and modules (`render_catalogue`), and the cost table against the owner's main Smart setting
(`CostTable.render`). No memory facts, no directives, no other project's files.

The answer is composed by code from the pass-through record of every tool call: every result verbatim and in order, then
the model's short note, then a line when the run was cut. The proposals' delivery items come from the record too, so a
run cut after a proposal still posts it; the agent answers success whenever it got that far. The only failure paths: an
empty instruction and a prompt that cannot be built, both before any tool can run.

Nothing of the instruction or a proposal is logged: one start line and one summary line of tool names.
"""

import asyncio
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Tuple

from ..agents.base_agent import BaseAgent
from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse, DeliveryItem
from ..domain.external_task_entry import TaskEntry, task_entry
from ..domain.llm import PROMPT_CACHE_BOUNDARY, LLMRequest, LLMResponse, Message, MessagePart, ToolCall
from ..domain.project_draft_receipt import PROJECT_DRAFT_DELIVERY
from ..domain.project_mode import modes_of
from ..domain.project_inbox_sending import (
    QUOTED_OWNER_WORDS_FIELD,
    InboxSender,
    inbox_sender,
    is_background_run,
    project_room,
)
from ..domain.project_management_texts import (
    ANSWER_CUT,
    ANSWER_CUT_BEFORE_ANY_TOOL,
    ANSWER_EMPTY,
    ANSWER_NOTE_HEAD,
    ANSWER_RESULTS_HEAD,
    ANSWER_UNAVAILABLE_PLACE,
    ANSWER_UNAVAILABLE_SYSTEM,
    ANSWER_UNAVAILABLE_TURN,
    ERROR_FAILED,
    GET_PROJECT_TOOL,
    LIST_PROJECTS_TOOL,
    PROPOSE_BIND_TOOL,
    PROPOSE_CLOSE_SUBPROJECT_TOOL,
    PROPOSE_CLOSE_TOOL,
    PROPOSE_MODEL_TOOL,
    PROPOSE_MODULE_ATTACH_TOOL,
    PROPOSE_MODULE_DETACH_TOOL,
    PROPOSE_NEW_PROJECT_TOOL,
    PROPOSE_MODE_TOOL,
    PROPOSE_RENAME_TOOL,
    PROPOSE_RESTRUCTURE_TOOL,
    PROPOSE_SUBPROJECT_TOOL,
    PROPOSE_UNBIND_TOOL,
    SEND_TO_PROJECT_INBOX_TOOL,
    WITHDRAW_INBOX_ITEM_TOOL,
    render_place,
)
from ..domain.project_proposal import ProjectPlace, ProjectPlaceKind
from ..domain.retry_policy import NO_RETRY_POLICY
from ..domain.run_deadline import CURRENT_RUN_DEADLINE
from ..domain.setting_registry import THINKING_EFFORTS
from ..domain.turn_clock import CURRENT_TURN_CLOCK
from ..infrastructure.agent_config import PROJECTS as CONFIG
from ..infrastructure.agent_coordinator import AgentCoordinator
from ..infrastructure.agent_manifest import PROJECTS, VOICE_CALL_CHAIN
from ..infrastructure.delegation_engine import DelegationEngine, DelegationResult, LocalToolHandler, ToolResult
from ..infrastructure.external_task_tools import recorded
from ..infrastructure.project_management_tools import (
    declarations,
    make_send_to_project_inbox_handler,
    make_withdraw_inbox_item_handler,
    make_get_project_handler,
    make_list_projects_handler,
    make_propose_bind_handler,
    make_propose_close_handler,
    make_propose_model_handler,
    make_propose_module_attach_handler,
    make_propose_module_detach_handler,
    make_propose_new_project_handler,
    make_propose_mode_handler,
    make_propose_rename_handler,
    make_propose_unbind_handler,
    make_structure_handler,
)
from ..ports.llm_port import AgentExecutionContext
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..ports.prompt_builder_port import PromptBuilderPort
    from ..services.project_management_service import ProjectManagementService
    from ..services.project_structure_service import ProjectStructureService

AGENT_TYPE = PROJECTS.agent_type
SLACK = "slack"
EMPTY_INSTRUCTION = "The instruction is empty: give the owner's own description of the work, or his question."

Record = List[Tuple[ToolCall, ToolResult]]


def run_place_kind(context: Mapping[str, Any]) -> Optional[ProjectPlaceKind]:
    """The place a run that is not a chat turn is in, decided first and by code (PROJECT_INBOX_RFC §4.4): the owner's
    request in a voice call (`VOICE`), a run `notify` started (`BACKGROUND`); None for a chat turn or no entry."""
    if task_entry(context) is TaskEntry.VOICE:
        return ProjectPlaceKind.VOICE
    if is_background_run(context):
        return ProjectPlaceKind.BACKGROUND
    return None


def refusal_reason(context: Mapping[str, Any], has_service: bool) -> Optional[str]:
    """Why this run may not touch projects (a short log word), or None. A voice request and a background run are
    decided first, before any platform or place: a voice request reached through exactly `VOICE_CALL_CHAIN` then this
    agent, a background run straight from its Smart (the call chain is exactly this agent). Otherwise the owner's own
    chat turn, reached straight from its Smart. Then a service in this deployment and a user. The platform and the
    place are checked after (`execute`)."""
    kind = run_place_kind(context)
    chain = list(context.get(AgentCoordinator.CALL_CHAIN_KEY) or [])
    if kind is ProjectPlaceKind.VOICE:
        expected = [*VOICE_CALL_CHAIN, PROJECTS.agent_id]
    elif kind is ProjectPlaceKind.BACKGROUND or task_entry(context) is TaskEntry.CHAT:
        expected = [PROJECTS.agent_id]
    else:
        return "no_turn"
    if chain != expected:
        return "not_top_level"
    if not has_service:
        return "no_service"
    if not context.get("user_id"):
        return "no_user"
    return None


def turn_channel(context: Mapping[str, Any]) -> Tuple[str, str, str]:
    """`(platform, channel_id, channel_type)` of the turn: the chat the orchestrator's turn came from."""
    metadata = context.get("metadata") or {}
    return (str(context.get("origin_platform") or ""), str(context.get("origin_channel_id") or ""),
            str(metadata.get("channel_type") or "") if isinstance(metadata, dict) else "")


def compose_answer(record: Record, note: str, *, cut: bool) -> str:
    """Every result verbatim and in order, the note, and the cut line."""
    blocks: List[str] = []
    if record:
        blocks.append("\n\n".join([ANSWER_RESULTS_HEAD, *(result.result_str for _, result in record)]))
    if note:
        blocks.append(f"{ANSWER_NOTE_HEAD}\n{note}")
    if cut:
        blocks.append(ANSWER_CUT if record else ANSWER_CUT_BEFORE_ANY_TOOL)
    return "\n\n".join(blocks) or ANSWER_EMPTY


def soft_deadline(started: float, now: float) -> float:
    """`soft_deadline_s` from the start, earlier under the caller's turn clock or its own timeout (monotonic)."""
    deadline = started + CONFIG.soft_deadline_s
    clock = CURRENT_TURN_CLOCK.get()
    if clock is not None:
        deadline = min(deadline, now + clock.call_timeout(now) - CONFIG.caller_margin_s)
    outer = CURRENT_RUN_DEADLINE.get()
    if outer is not None:
        deadline = min(deadline, outer - CONFIG.caller_margin_s)
    return deadline


class ProjectsAgent(BaseAgent):
    """The projects specialist. One instance per user; every piece of a run's state is a local of `execute`."""

    # A whole-execution retry after a proposal would propose twice (and the second is refused as a repeat).
    RETRY_POLICY = NO_RETRY_POLICY

    def __init__(
        self,
        config: AgentConfig,
        execution_context: AgentExecutionContext,
        service: Optional["ProjectManagementService"],
        prompt_builder: "PromptBuilderPort",
        thinking: Optional[str] = None,
        monotonic: Callable[[], float] = time.monotonic,
        structure: Optional["ProjectStructureService"] = None,
    ) -> None:
        """`service` is None in a deployment without projects: every run then answers `ANSWER_UNAVAILABLE_SYSTEM`.
        `thinking` is the user's `agent_thinking["projects"]`; None takes the config's effort. `structure` is the
        service of the proposals about subprojects (None: those tools are not served)."""
        super().__init__(config)
        self._set_execution_context(execution_context)
        self._llm = execution_context.provider
        self.model_name = execution_context.model_name
        self._service = service
        self._prompt_builder = prompt_builder
        self.thinking = thinking if thinking is not None else CONFIG.thinking_effort
        self._monotonic = monotonic
        self._structure = structure

    async def can_handle(self, message: AgentMessage) -> bool:
        return message.intent == AgentIntent.QUERY

    def _on_agent_start(self, text: str = "") -> None:
        """The instruction carries the owner's words about his work: never logged."""
        logger.info(f"[{self.agent_id}] start")

    async def execute(self, message: AgentMessage) -> AgentResponse:
        started = self._monotonic()
        context = message.context
        user_id = str(context.get("user_id") or "")
        instruction = str(message.payload.get("query") or "")
        self._on_agent_start()
        service = self._service
        reason = refusal_reason(context, service is not None)
        if reason is not None or service is None:
            return self._unavailable(message, reason or "no_service")
        if not instruction.strip():
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=EMPTY_INSTRUCTION)
        platform, channel_id, channel_type = turn_channel(context)
        run_kind = run_place_kind(context)
        if run_kind is None and platform != SLACK and project_room(context, user_id) is not None:
            # Off Slack only the owner's primary chat is served, and a project's turn is never his primary chat.
            return self._unavailable(message, "not_slack")

        async def read_place() -> Optional[ProjectPlace]:
            if run_kind is not None:     # a call or a background run: no channel decides anything
                return ProjectPlace(run_kind, platform, channel_id, channel_type)
            return await service.place(user_id, platform, channel_id, channel_type)

        place_result, prompt_result = await asyncio.gather(
            read_place(), self._build_prompt(user_id, context.get("account_id")), return_exceptions=True)
        for result in (place_result, prompt_result):
            if isinstance(result, BaseException) and not isinstance(result, Exception):
                raise result     # a cancel of this turn, never an answer
        if isinstance(prompt_result, Exception):
            self._on_agent_error(prompt_result, "prompt_builder")
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id,
                                         error=f"PromptBuilder failed: {prompt_result}")
        if isinstance(place_result, Exception):
            logger.error("[ProjectsAgent] user=%s place not read: %s", user_id[:8], type(place_result).__name__)
            return self._reply(message, ERROR_FAILED, [])
        # A chat turn off Slack is served only in the owner's primary chat (A3), and there without proposals, whose
        # button lives in Slack.
        if run_kind is None and platform != SLACK and not (
                isinstance(place_result, ProjectPlace) and place_result.kind is ProjectPlaceKind.PRIMARY):
            return self._unavailable(message, "not_slack")
        if not isinstance(place_result, ProjectPlace):
            return self._unavailable(message, "place")
        place = place_result
        proposals = run_kind is None and platform == SLACK
        try:
            type_here = await service.project_type_here(user_id, place) if proposals else None
            state = await self._state(service, user_id, place, proposals, type_here)
        except Exception as e:
            logger.error("[ProjectsAgent] user=%s state not read: %s", user_id[:8], type(e).__name__)
            return self._reply(message, ERROR_FAILED, [])

        record: Record = []
        providers = service.smart_providers()
        tools = declarations(place.kind, sorted(t.value for t in service.packages.types),
                             service.packages.modules_for(type_here), providers, THINKING_EFFORTS, proposals=proposals,
                             modes=[m for t in sorted(x.value for x in service.packages.types) for m in modes_of(t)])
        sending = _sending(message, place, user_id)
        if sending is None:
            tools = [tool for tool in tools if tool["name"] not in _INBOX_TOOLS]
        if self._structure is None:
            tools = [tool for tool in tools if tool["name"] not in _STRUCTURE_TOOLS]
        offered = {tool["name"] for tool in tools}
        handlers = {name: handler for name, handler in
                    self._handlers(service, user_id, place, sending, self._structure).items()
                    if name in offered}
        prompt = str(prompt_result)
        boundary = "" if PROMPT_CACHE_BOUNDARY in prompt else f"\n\n{PROMPT_CACHE_BOUNDARY}"
        base = LLMRequest(model_name=self.model_name, system_instruction=f"{prompt}{boundary}\n\n{state}",
                          messages=[Message(role="user", parts=[MessagePart(text=instruction)])], tools=tools,
                          thinking=self.thinking, max_tokens=CONFIG.max_tokens)
        deadline = soft_deadline(started, self._monotonic())

        async def call_llm(request: LLMRequest, turn: int = 0) -> LLMResponse:
            left = int(deadline - self._monotonic())
            return await self._call_llm(
                request.model_copy(update={"timeout": max(1, min(CONFIG.call_timeout_s, left))}), turn)

        outcome, cut = await self._run(DelegationEngine(self.coordinator).execute(
            call_llm=call_llm, base_request=base, context=dict(context), max_turns=CONFIG.max_turns,
            calling_agent_id=self.agent_id, local_tools=recorded(handlers, record), use_turn_clock=False,
            allow_delegation=False), deadline, user_id)
        note = (outcome.text or "").strip() if outcome is not None else ""
        logger.info("[ProjectsAgent] user=%s place=%s tools=%s proposals=%s cut=%s ms=%s", user_id[:8],
                    place.kind.value, ",".join(call.name for call, _ in record) or "-", len(_proposals(record)), cut,
                    int((self._monotonic() - started) * 1000))
        return self._reply(message, compose_answer(record, note, cut=cut), record)

    async def _build_prompt(self, user_id: str, account_id: Optional[str]) -> str:
        # No memory facts, directives or location: the work is described in the instruction.
        return await self._prompt_builder.build_for_agent(
            agent_type=AGENT_TYPE, user_id=user_id, account_id=account_id, include_biographical=False,
            include_directives=False, include_location=False)

    @staticmethod
    async def _state(service: "ProjectManagementService", user_id: str, place: ProjectPlace,
                     proposals: bool = True, type_here: Optional[str] = None) -> str:
        """The block after the cache boundary: where the turn is, the catalogue, the cost table. A run that cannot
        propose (a call, a background run, a main chat off Slack) reads where it is only: the catalogue, the costs and
        an open proposal serve proposals. `type_here`: the type of the project whose channel this is."""
        if not proposals:
            return f"WHERE THIS TURN IS\n{render_place(place, proposals=False)}"
        table = await service.cost_table(user_id)
        proposal = await service.open_proposal(user_id, place)
        where = render_place(place) + (f"\n{proposal}" if proposal is not None else "")
        return "\n\n".join([
            f"WHERE THIS TURN IS\n{where}",
            f"WHAT CAN BE BUILT\n{service.catalogue_text(type_here)}",
            f"MODELS AND THEIR COST\n{table.render()}",
        ])

    @staticmethod
    def _handlers(service: "ProjectManagementService", user_id: str, place: ProjectPlace,
                  sending: Optional["_Sending"] = None,
                  structure: Optional["ProjectStructureService"] = None) -> Dict[str, LocalToolHandler]:
        async def propose_new(args: Mapping[str, Any]) -> Any:
            return await service.propose_new_project(
                user_id, place, slug=args["slug"], project_type=args["project_type"], modules=args["modules"],
                brief=args["brief"], provider=args["provider"], tier=args["tier"],
                thinking_effort=args.get("thinking_effort"), type_reason=args["type_reason"],
                modules_reason=args["modules_reason"], model_reason=args["model_reason"],
                title=args.get("title"), aliases=args.get("aliases") or (), description=args.get("description"),
                mode=args.get("mode") or None, mode_reason=args.get("mode_reason"),
                owner_named_model=args.get("owner_named_model") is True)

        async def propose_bind(slug: str, reason: str) -> Any:
            return await service.propose_bind(user_id, place, slug=slug, reason=reason)

        async def attach(args: Mapping[str, Any]) -> Any:
            return await service.propose_module_attach(user_id, place, module=args["module"], reason=args["reason"])

        async def detach(args: Mapping[str, Any]) -> Any:
            return await service.propose_module_detach(user_id, place, module=args["module"], reason=args["reason"])

        async def model(args: Mapping[str, Any]) -> Any:
            return await service.propose_model(
                user_id, place, provider=args["provider"], tier=args["tier"],
                thinking_effort=args.get("thinking_effort"), reason=args["reason"], trade_off=args["trade_off"],
                offer_fresh_start=args["offer_fresh_start"])

        async def unbind(args: Mapping[str, Any]) -> Any:
            return await service.propose_unbind(user_id, place, reason=args["reason"])

        async def close(args: Mapping[str, Any]) -> Any:
            return await service.propose_close(user_id, place, outcome=args["outcome"], reason=args["reason"],
                                               slug=args.get("project"),
                                               subproject_closes=args.get("subproject_closes") or ())

        async def rename(args: Mapping[str, Any]) -> Any:
            return await service.propose_rename(user_id, place, title=args["title"], aliases=args.get("aliases"),
                                                reason=args["reason"], slug=args.get("project"),
                                                description=args.get("description"),
                                                subproject=args.get("subproject"))

        async def mode(args: Mapping[str, Any]) -> Any:
            return await service.propose_mode(user_id, place, mode=args["mode"], reason=args["reason"],
                                              subproject=args.get("subproject"))

        async def read_one(slug: Optional[str], part: Optional[str], closed: bool) -> str:
            return await service.project_view(user_id, place, slug, part, closed)

        async def read_all() -> str:
            return await service.projects_view(user_id, place)

        inbox: Dict[str, LocalToolHandler] = {}
        if sending is not None:
            async def send(project: str, text: str, file_ref: Optional[str]) -> str:
                return await service.send_to_inbox(user_id, sending.account_id, place, sending.sender, project=project,
                                                   text=text, file_ref=file_ref, quoted=sending.quoted)

            async def withdraw(project: str, item: str) -> str:
                return await service.withdraw_inbox_item(user_id, place, project=project, item=item)

            inbox = {SEND_TO_PROJECT_INBOX_TOOL: make_send_to_project_inbox_handler(send),
                     WITHDRAW_INBOX_ITEM_TOOL: make_withdraw_inbox_item_handler(withdraw)}

        return {
            **inbox,
            GET_PROJECT_TOOL: make_get_project_handler(read_one),
            LIST_PROJECTS_TOOL: make_list_projects_handler(read_all),
            PROPOSE_NEW_PROJECT_TOOL: make_propose_new_project_handler(propose_new),
            PROPOSE_BIND_TOOL: make_propose_bind_handler(propose_bind),
            PROPOSE_MODULE_ATTACH_TOOL: make_propose_module_attach_handler(attach),
            PROPOSE_MODULE_DETACH_TOOL: make_propose_module_detach_handler(detach),
            PROPOSE_MODEL_TOOL: make_propose_model_handler(model),
            PROPOSE_UNBIND_TOOL: make_propose_unbind_handler(unbind),
            PROPOSE_CLOSE_TOOL: make_propose_close_handler(close),
            PROPOSE_RENAME_TOOL: make_propose_rename_handler(rename),
            PROPOSE_MODE_TOOL: make_propose_mode_handler(mode),
            **(ProjectsAgent._structure_handlers(structure, user_id, place) if structure is not None else {}),
        }

    @staticmethod
    def _structure_handlers(structure: "ProjectStructureService", user_id: str,
                            place: ProjectPlace) -> Dict[str, LocalToolHandler]:
        """The three structure tools, offered only when the agent has the structure service."""
        async def subproject(args: Mapping[str, Any]) -> Any:
            return await structure.propose_subproject(
                user_id, place, title=args["title"], aliases=args.get("aliases") or (),
                description=args["description"], project_type=args["type"], mode=args["mode"],
                mode_reason=args["mode_reason"], brief=args["brief"], moves=args.get("moves") or (),
                reason=args["reason"])

        async def restructure(args: Mapping[str, Any]) -> Any:
            return await structure.propose_restructure(
                user_id, place, opens=args.get("opens") or (), closes=args.get("closes") or (),
                moves=args.get("moves") or (), reason=args["reason"])

        async def close_subproject(args: Mapping[str, Any]) -> Any:
            return await structure.propose_close_subproject(
                user_id, place, subproject=args["subproject"], outcome=args["outcome"],
                summary={"done": args["done"], "result": args["result"], "ending": args["ending"]},
                reason=args["reason"])

        return {PROPOSE_SUBPROJECT_TOOL: make_structure_handler(subproject),
                PROPOSE_RESTRUCTURE_TOOL: make_structure_handler(restructure),
                PROPOSE_CLOSE_SUBPROJECT_TOOL: make_structure_handler(close_subproject)}

    async def _run(self, engine_run: Any, deadline: float, user_id: str) -> Tuple[Optional[DelegationResult], bool]:
        """The engine under the soft deadline. Returns its result (None when it did not finish) and whether the run was
        cut: the deadline, an exception, or the turn cap."""
        engine = asyncio.ensure_future(engine_run)
        outcome: Optional[DelegationResult] = None
        cut = False
        try:
            done, _ = await asyncio.wait({engine}, timeout=max(0.0, deadline - self._monotonic()))
            if engine in done:
                outcome = engine.result()
                cut = outcome.failed
            else:
                cut = True
                logger.warning("[ProjectsAgent] user=%s soft deadline reached; answering from what ran", user_id[:8])
        except Exception as exc:   # the answer is built from the record on any exit
            logger.warning("[ProjectsAgent] user=%s engine ended with %s", user_id[:8], type(exc).__name__)
            cut = True
        finally:
            if not engine.done():
                engine.cancel()
            await asyncio.gather(engine, return_exceptions=True)
        return outcome, cut

    def _unavailable(self, message: AgentMessage, reason: str) -> AgentResponse:
        logger.info("[ProjectsAgent] user=%s refused: %s", str(message.context.get("user_id") or "")[:8], reason)
        line = {"no_service": ANSWER_UNAVAILABLE_SYSTEM, "place": ANSWER_UNAVAILABLE_PLACE}.get(
            reason, ANSWER_UNAVAILABLE_TURN)
        return self._reply(message, line, [])

    def _reply(self, message: AgentMessage, text: str, record: Record) -> AgentResponse:
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=text,
                                     delivery_items=_proposals(record), history_context=None)


_INBOX_TOOLS = frozenset({SEND_TO_PROJECT_INBOX_TOOL, WITHDRAW_INBOX_ITEM_TOOL})
_STRUCTURE_TOOLS = frozenset({PROPOSE_SUBPROJECT_TOOL, PROPOSE_RESTRUCTURE_TOOL, PROPOSE_CLOSE_SUBPROJECT_TOOL})


@dataclass(frozen=True)
class _Sending:
    """What a send of this run carries besides the model's arguments, all set by code: the sender read from the run's
    context, the account, and the quote Smart passed in the delegation payload (`quoted_owner_words`)."""
    sender: InboxSender
    account_id: str
    quoted: str


def _sending(message: AgentMessage, place: ProjectPlace, user_id: str) -> Optional[_Sending]:
    """The sending side of this run, or None where nothing is sent (a channel bound to nothing; a project's channel
    whose project the run's context does not name)."""
    context = message.context
    try:
        sender = inbox_sender(place.kind, context, user_id, f"{context.get('run_origin') or 'run'}:{message.task_id}",
                              place_slug=place.slug)
    except ValueError:
        return None
    return _Sending(sender=sender, account_id=str(context.get("account_id") or ""),
                    quoted=str(message.payload.get(QUOTED_OWNER_WORDS_FIELD) or ""))


def _proposals(record: Record) -> List[DeliveryItem]:
    """The proposals of every call that stored one, in call order."""
    return [item for _, result in record for item in result.delivery_items if item.type == PROJECT_DRAFT_DELIVERY]
